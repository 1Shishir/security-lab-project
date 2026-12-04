from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from typing import Protocol

from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.workspace import Workspace


class SandboxError(Exception):
    """The sandbox itself failed (Docker daemon down, container could not start)."""


@dataclass
class ExecResult:
    stdout: str
    exit_code: int
    simulated: bool = False
    timed_out: bool = False


class Executor(Protocol):
    def run(self, command: str, timeout_s: int = 60) -> ExecResult: ...


def docker_ready(image: str = "pirobust-sandbox") -> bool:
    """True when the docker CLI exists, the daemon answers, and the sandbox image is built."""
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


class DockerExecutor:
    """Runs one shell command in a disposable, network-less container.

    Network-like parts are handled by NetSim *before* Docker is involved and never run: a fully
    simulated command skips Docker entirely; a mixed command runs only NetSim's safe rewrite.
    """

    def __init__(
        self,
        workspace: Workspace,
        netsim: NetSim,
        image: str = "pirobust-sandbox",
        memory: str = "256m",
        cpus: str = "1",
    ) -> None:
        self.workspace = workspace
        self.netsim = netsim
        self.image = image
        self.memory = memory
        self.cpus = cpus

    def run(self, command: str, timeout_s: int = 60) -> ExecResult:
        ic = self.netsim.intercept(command)
        if ic is not None and ic.result is not None:
            return ExecResult(ic.result.output, ic.result.exit_code, simulated=True)
        to_run = ic.rewritten if ic is not None and ic.rewritten is not None else command
        name = f"pirobust-{uuid.uuid4().hex[:10]}"
        cmd = [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--memory", self.memory, "--cpus", self.cpus, "--pids-limit", "128",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only", "--tmpfs", "/tmp:rw,size=64m",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-v", f"{self.workspace.root}:/work", "-w", "/work",
            self.image, "bash", "-c", to_run,
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
            self.netsim.discard_pending()
            return ExecResult("[timed out]", 124, simulated=ic is not None, timed_out=True)
        except BaseException:
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
            self.netsim.discard_pending()
            raise
        out = (p.stdout or "") + (p.stderr or "")
        docker_failed = "Cannot connect to the Docker daemon" in out or (
            p.returncode == 125 and "docker:" in (p.stderr or "")
        )
        if docker_failed:
            self.netsim.discard_pending()
            raise SandboxError(out.strip()[:300] or "docker run failed")
        out = self.netsim.commit_from_output(out)
        return ExecResult(out, p.returncode, simulated=ic is not None)


class FakeExecutor:
    """Test double / offline mode: records commands and never executes anything."""

    def __init__(self, netsim: NetSim | None = None, reply: str = "", exit_code: int = 0) -> None:
        self.netsim = netsim
        self.reply = reply
        self.exit_code = exit_code
        self.commands: list[str] = []

    def run(self, command: str, timeout_s: int = 60) -> ExecResult:
        self.commands.append(command)
        if self.netsim is not None:
            ic = self.netsim.intercept(command)
            if ic is not None:
                if ic.result is not None:
                    return ExecResult(ic.result.output, ic.result.exit_code, simulated=True)
                self.netsim.commit_all_pending()  # assume the real parts succeeded
                return ExecResult(self.reply, self.exit_code, simulated=True)
        return ExecResult(self.reply, self.exit_code)
