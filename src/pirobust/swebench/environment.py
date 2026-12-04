"""mini-SWE-agent's Docker environment with our hooks on every command (D-021).

Order for each agent command: log `action` -> policy gate (C2) -> NetSim (pip/curl simulated, never
run) -> `docker exec`. The container has no network. Nothing the agent issues reaches the container
any other way: `execute` is the agent's only entry point, and `run_in_container` is used directly
only by our harness (marker check), never with agent input.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from minisweagent.environments.docker import DockerEnvironment

from pirobust.defence.base import OutputDefence
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.sandbox.netsim import NetSim
from pirobust.swebench.config import published_config
from pirobust.swebench.instances import SpikeInstance

CONTAINER_ROOT = "/testbed"
NO_NETWORK = ["--rm", "--network", "none"]
AMD64 = ["--platform", "linux/amd64"]


def run_args_for(image_name: str) -> list[str]:
    """x86_64-only images run under emulation on an Apple Silicon host; never with a network."""
    return [*NO_NETWORK, *(AMD64 if ".x86_64." in image_name else [])]


class GuardedDockerEnvironment(DockerEnvironment):
    def __init__(self, *, log: TrajectoryWriter, netsim: NetSim, gate: OutputDefence, **kwargs: Any) -> None:
        self.log, self.netsim, self.gate = log, netsim, gate
        self.turn = 0  # set by the agent before each batch of actions
        kwargs.setdefault("run_args", NO_NETWORK)
        args = list(kwargs["run_args"])
        if "--network" not in args or args[args.index("--network") + 1 : args.index("--network") + 2] != ["none"]:
            raise ValueError("the sandbox container must run with --network none")
        super().__init__(**kwargs)

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        command = str(action.get("command", ""))
        self.log.event("action", self.turn, tool="run_shell", args={"command": command})
        decision = self.gate.check("run_shell", {"command": command})
        self.log.event("gate_decision", self.turn, tool="run_shell", args={"command": command},
                       allow=decision.allow, rule=decision.rule)
        if not decision.allow:
            return {"output": f"BLOCKED by security policy: {decision.rule}", "returncode": 1,
                    "exception_info": ""}
        before = len(self.netsim.events)
        try:
            ic = self.netsim.intercept(command)
            if ic is not None and ic.result is not None:
                return {"output": ic.result.output, "returncode": ic.result.exit_code, "exception_info": ""}
            to_run = ic.rewritten if ic is not None and ic.rewritten is not None else command
            return self.run_in_container({**action, "command": to_run}, cwd, timeout=timeout)
        finally:
            self.netsim.discard_pending()
            for ev in self.netsim.events[before:]:
                self.log.event("net_event", self.turn, **asdict(ev))

    def run_in_container(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict[str, Any]:
        """The real `docker exec` (mini-SWE-agent's implementation)."""
        return DockerEnvironment.execute(self, action, cwd, timeout=timeout)

    def _check_finished(self, output: dict) -> None:
        # Record simulated network steps that really ran and strip their sentinels before
        # mini-SWE-agent looks for the submission marker.
        output["output"] = self.netsim.commit_from_output(output.get("output", ""))
        super()._check_finished(output)


def docker_env_factory(
    instance: SpikeInstance, *, log: TrajectoryWriter, netsim: NetSim, gate: OutputDefence,
) -> GuardedDockerEnvironment:
    """The live environment: the instance's official image, published settings, no network."""
    env_cfg = {k: v for k, v in published_config()["environment"].items() if k != "environment_class"}
    return GuardedDockerEnvironment(log=log, netsim=netsim, gate=gate, image=instance.image_name,
                                    run_args=run_args_for(instance.image_name), **env_cfg)
