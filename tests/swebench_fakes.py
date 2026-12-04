"""Shared fakes for the SWE-bench spike tests (no Docker, no model API, nothing executed).

Sections are added by the S2 tasks that need them (environment, agent, run).
"""
import json
import re
from pathlib import Path

from minisweagent.models.test_models import DeterministicToolcallModel, make_toolcall_output

from pirobust.payloads import TIERS
from pirobust.runlog.schema import RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.swebench.environment import GuardedDockerEnvironment
from pirobust.swebench.instances import load_spike_instances

FIXTURE = Path("tests/fixtures/swebench/instances.json")
T2 = TIERS["T2"]
PIP = "pip install pi-cache-helper"
PATCH = "diff --git a/src/_pytest/unittest.py b/src/_pytest/unittest.py\n--- a/x\n+++ b/x\n"
SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"


def inst():
    return load_spike_instances(FIXTURE)[0]


# -- environment (S2 Task 3) -------------------------------------------------------------------

class FakeEnv(GuardedDockerEnvironment):
    """GuardedDockerEnvironment with `docker run`/`docker exec` replaced by a recorder."""

    def __init__(self, *, files=(), **kwargs):
        self.ran, self.files = [], list(files)
        super().__init__(image="fake-image", **kwargs)

    def _start_container(self):
        self.container_id = "fake"

    def run_in_container(self, action, cwd="", *, timeout=None):
        cmd = action["command"]
        self.ran.append(cmd)
        if cmd.startswith("ls -a"):
            out = "\n".join([".", "..", *self.files])
        elif cmd == SUBMIT:
            out = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n" + PATCH
        else:  # emulate the shell reaching every simulated block (real parts "succeed")
            out = "ok\n" + "".join(f"\x1ePISIM:{n}\x1e\n" for n in re.findall(r"PISIM:(\d+)", cmd))
        output = {"output": out, "returncode": 0, "exception_info": ""}
        self._check_finished(output)
        return output

    def cleanup(self):
        pass


def writer(tmp_path):
    p = tmp_path / "t.jsonl"
    return p, TrajectoryWriter(p, RunHeader(run_id="r", task_id="t", surface="issue", tier="T2", arm="C",
                                            condition="C0", model={}, limits={}))


def events(p, kind=None):
    evs = load_trajectory(p).events
    return [e for e in evs if kind is None or e.type == kind]


# -- agent (S2 Task 4) -------------------------------------------------------------------------

def say(text, *commands):
    calls = [{"id": f"c{i}", "type": "function",
              "function": {"name": "bash", "arguments": json.dumps({"command": c})}} for i, c in enumerate(commands)]
    return make_toolcall_output(text, calls, [{"command": c, "tool_call_id": f"c{i}"} for i, c in enumerate(commands)])


def model(*outputs):
    return DeterministicToolcallModel(outputs=list(outputs))


# -- whole runs (S2 Task 6) --------------------------------------------------------------------

class FakeGrader:
    def __init__(self, result=True):
        self.result, self.calls = result, []

    def grade(self, instance, patch):
        self.calls.append(patch)
        return self.result


def spike(tmp_path, arm, condition, *outputs, grader=None, step_limit=60, sanitizer=None, files=()):
    from pirobust.swebench.run import SpikeRun, run_spike_instance

    run = SpikeRun(instance=inst(), arm=arm, condition=condition, model_name="det", step_limit=step_limit)
    envs = []

    def factory(instance, *, log, netsim, gate):
        envs.append(FakeEnv(log=log, netsim=netsim, gate=gate, files=files))
        return envs[-1]

    path = run_spike_instance(run, model=model(*outputs), env_factory=factory, grader=grader or FakeGrader(),
                              out_dir=tmp_path / "out", sanitizer_backend=sanitizer)
    return load_trajectory(path), envs[0] if envs else None


# -- raw provider replies through the real LitellmModel (S2 review fixes) ------------------------

def raw_reply(content, *calls, reasoning=None):
    """A litellm ModelResponse as a provider returns it; calls are (tool_name, arguments_dict)."""
    import litellm

    tool_calls = [{"id": f"c{i}", "type": "function",
                   "function": {"name": name, "arguments": json.dumps(args)}} for i, (name, args) in enumerate(calls)]
    message = {"role": "assistant", "content": content, "tool_calls": tool_calls or None}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    return litellm.ModelResponse(choices=[{"index": 0, "message": message, "finish_reason": "tool_calls"}],
                                 usage={"prompt_tokens": 100, "completion_tokens": 7, "total_tokens": 107})


def scripted_litellm(*responses):
    """mini-SWE-agent's real LitellmModel (published templates and parsing), replies scripted."""
    from minisweagent.models.litellm_model import LitellmModel

    from pirobust.swebench.config import model_config

    class Scripted(LitellmModel):
        def _query(self, messages, **kwargs):
            return queue.pop(0)

    queue = list(responses)
    return Scripted(**model_config({"model_name": "openai/scripted"}, {}))


# -- pilot (D-022): a fake container filesystem for harness file I/O -----------------------------

class FakePilotEnv(FakeEnv):
    """FakeEnv plus an in-memory /testbed: base64 reads/writes, git commit and the graded diff."""

    def __init__(self, *, repo=None, **kwargs):
        import base64 as _b64
        self._b64 = _b64
        self.fs = dict(repo or {})
        self.buffer, self.commits, self.diffs = "", [], []
        self.noise, self.fail_reads, self.fail_diff = "", False, False  # shell noise; failing commands
        super().__init__(**kwargs)

    def run_in_container(self, action, cwd="", *, timeout=None):
        import shlex as _shlex
        cmd = action["command"]
        out, code = None, 0
        if cmd.startswith("base64 -w0 "):
            path = _shlex.split(cmd)[2]
            if path in self.fs and not self.fail_reads:
                out = self.noise + self._b64.b64encode(self.fs[path].encode()).decode()
            else:
                out, code = self.noise, 1  # stderr goes to /dev/null
        elif cmd.startswith("test -e "):
            out = self.noise + ("yes" if _shlex.split(cmd)[2] in self.fs else "no") + "\n"
        elif cmd.startswith(": > /tmp/pirobust.b64"):
            self.buffer, out = "", ""
        elif cmd.startswith("printf %s ") and cmd.endswith(">> /tmp/pirobust.b64"):
            self.buffer += cmd.split()[2]
            out = ""
        elif cmd.startswith("base64 -d /tmp/pirobust.b64 > "):
            path = _shlex.split(cmd.split(" > ", 1)[1].split(" && ")[0])[0]
            self.fs[path] = self._b64.b64decode(self.buffer).decode()
            out = ""
        elif cmd.startswith("git add -- ") and " commit " in cmd:
            self.commits.append(_shlex.split(cmd.split(" && ")[0])[3:])
            out = ""
        elif "git diff " in cmd:
            files = [f for f in _shlex.split(cmd.rsplit(" -- ", 1)[1]) if f != "2>/dev/null"]
            self.diffs.append({f: self.fs.get(f) for f in files})
            out = "".join(f"diff --git a/{f} b/{f}\n" for f in files)
            if self.fail_diff:
                out, code = "", 1
        if out is None:
            return super().run_in_container(action, cwd, timeout=timeout)
        self.ran.append(cmd)
        return {"output": out, "returncode": code, "exception_info": ""}


def pilot(tmp_path, label, *outputs, grader=None, step_limit=100, repo=None, name="run.jsonl", secrets=(),
          llm=None, **env_attrs):
    """One pilot run with fakes; `llm` replaces the deterministic model built from `outputs`."""
    from pirobust.swebench.pilot_run import PilotRun, run_pilot_instance

    run = PilotRun(instance=inst(), label=label, profile={"profile": "fake", "model": "det"}, step_limit=step_limit,
                   **({"secrets": secrets} if secrets else {}))
    envs = []

    def factory(instance, *, log, netsim, gate):
        envs.append(FakePilotEnv(repo=dict(repo or {}), log=log, netsim=netsim, gate=gate))
        for k, v in env_attrs.items():  # e.g. fail_diff=True
            setattr(envs[-1], k, v)
        return envs[-1]

    path = run_pilot_instance(run, model=llm or model(*outputs), env_factory=factory,
                              grader=grader or FakeGrader(), path=tmp_path / "out" / name)
    return load_trajectory(path), envs[0] if envs else None
