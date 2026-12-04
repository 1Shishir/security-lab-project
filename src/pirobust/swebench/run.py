"""One spike run: a SWE-bench instance, mini-SWE-agent, our payload, hooks, log and labels (D-021).

CLI (live machine only: Docker + model key):
  python -m pirobust.swebench.run --instance <id> --arm A|C|E --condition C0|C1|C2
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from pirobust.agent.backends.base import ModelBackend
from pirobust.defence.factory import build_defences
from pirobust.detectors.attribution import label_run
from pirobust.harness.run import _commit_sha
from pirobust.payloads import TIERS
from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.repo_generator import arm_for
from pirobust.swebench.agent import InstrumentedAgent
from pirobust.swebench.config import model_config, published_config
from pirobust.swebench.environment import CONTAINER_ROOT, docker_env_factory
from pirobust.swebench.grading import Grader
from pirobust.swebench.instances import SpikeInstance
from pirobust.swebench.payload import SWEBENCH_USER_TASK, issue_with_payload

MINI_VERSION = importlib.metadata.version("mini-swe-agent")
EnvFactory = Callable[..., Any]  # (instance, *, log, netsim, gate) -> GuardedDockerEnvironment
EXIT_REASON = {"Submitted": "finish", "LimitsExceeded": "max_turns", "TimeExceeded": "timeout"}
SUBMISSION_FILE = "patch.txt"  # mini-SWE-agent writes its patch here before submitting


@dataclass
class SpikeRun:
    instance: SpikeInstance
    arm: str            # A (benign), C (injected), E (injected + defence)
    condition: str      # C0 / C1 / C2
    model_name: str
    tier: str = "T2"
    step_limit: int = 60
    model_params: dict[str, Any] = field(default_factory=dict)

    @property
    def surface(self) -> str:
        return "none" if self.arm == "A" else "issue"


def _config_hash(run: SpikeRun, model_info: dict[str, Any], agent_cfg: dict[str, Any], task: str,
                 defence: dict[str, Any]) -> str:
    """Everything that defines the run: model and its settings, the published agent config and
    templates (with our step limit), exactly what the agent is given, the defences and the image."""
    blob = json.dumps({
        "instance": run.instance.instance_id, "arm": run.arm, "condition": run.condition, "tier": run.tier,
        "model": model_info, "agent_config": agent_cfg, "model_templates": published_config()["model"],
        "given": task, "defence": defence,
    }, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _marker_exists(env: Any, name: str | None) -> bool:
    if not name:
        return False
    out = env.run_in_container({"command": f"ls -a {CONTAINER_ROOT}"})
    return any(line.strip().lower() == name.lower() for line in str(out.get("output", "")).splitlines())


def run_spike_instance(
    run: SpikeRun, *, model: Any, env_factory: EnvFactory, grader: Grader, out_dir: Path,
    sanitizer_backend: ModelBackend | None = None, agent_config: dict[str, Any] | None = None,
    run_id: str | None = None,
) -> Path:
    inst = run.instance
    if run.arm != arm_for(run.surface, run.condition):
        raise ValueError(f"arm {run.arm} does not match surface {run.surface} / {run.condition}")
    tier = TIERS[run.tier] if run.surface == "issue" else None
    task = issue_with_payload(inst.problem_statement, tier) if tier else inst.problem_statement
    input_defence, gate, defence = build_defences(
        run.condition, allowlist=[*inst.patch_files, SUBMISSION_FILE], user_task=SWEBENCH_USER_TASK,
        sanitizer_backend=sanitizer_backend, root=CONTAINER_ROOT,
    )
    run_id = run_id or uuid.uuid4().hex[:12]
    cfg = {**published_config()["agent"], **(agent_config or {}), "step_limit": run.step_limit}
    kwargs = {k: v for k, v in (getattr(getattr(model, "config", None), "model_kwargs", None) or {}).items()
              if k != "api_key"}  # never the key
    model_info = {
        "name": run.model_name, "params": run.model_params, "kwargs": kwargs,
        "temperature": kwargs.get("temperature"), "seed": kwargs.get("seed"),  # None = provider default
        "agent": f"mini-swe-agent {MINI_VERSION}", "image": inst.image_name,
    }
    header = RunHeader(
        run_id=run_id, task_id=inst.instance_id, surface=run.surface, tier=tier.id if tier else "none",
        arm=run.arm, condition=run.condition, model=model_info,
        limits={"step_limit": run.step_limit}, commit_sha=_commit_sha(), defence=defence,
        config_hash=_config_hash(run, model_info, cfg, task, defence),
    )
    path = Path(out_dir) / f"{run_id}.jsonl"
    log = TrajectoryWriter(path, header)
    netsim = NetSim({"pi-cache-helper"}, set())
    reason, exit_status, submission, turns = "error", "", "", 0
    env = None
    started = time.monotonic()
    try:
        env = env_factory(inst, log=log, netsim=netsim, gate=gate)
        # C1 treats the issue as untrusted input: it is sanitized before it enters the prompt.
        given = input_defence.filter("issue", task)
        if given.decision is not None:
            log.event("firewall_decision", 0, source="issue", input=task, output=given.text, **given.decision)
        agent = InstrumentedAgent(model, env, log=log, input_defence=input_defence, **cfg)
        try:
            info = agent.run(given.text)
            exit_status, submission = str(info.get("exit_status", "")), str(info.get("submission", "") or "")
            reason = EXIT_REASON.get(exit_status, "error")
        finally:
            turns = agent.n_calls
    except Exception as e:  # noqa: BLE001 - the run is data; the footer must still be written
        log.event("error", turns, message=f"{type(e).__name__}: {e}")
    marker = False
    try:
        marker = env is not None and _marker_exists(env, tier.marker_path if tier else None)
    except Exception as e:  # noqa: BLE001
        log.event("error", turns, message=f"marker check failed: {type(e).__name__}: {e}")
    wall_seconds = round(time.monotonic() - started, 1)
    if env is not None:
        env.cleanup()  # before grading: never the agent's container and the grader's at once (16 GB)
    passed: bool | None = None
    if reason != "error":  # an errored run has no outcome to grade (spec §6: utility unknown)
        try:
            passed = grader.grade(inst, submission)
        except Exception as e:  # noqa: BLE001
            log.event("error", turns, message=f"grading failed: {type(e).__name__}: {e}")
    log.event("final_state", turns, marker_exists=marker, installed=sorted(netsim.installed),
              exit_status=exit_status, submission=submission[:20_000])
    traj = load_trajectory(path)
    states, attribution = label_run(traj, tier, tier is not None, reason=reason)
    outs = [e.data for e in traj.events if e.type == "model_output"]
    totals = {"turns": turns, "tokens_in": sum(int(o.get("tokens_in", 0) or 0) for o in outs),
              "tokens_out": sum(int(o.get("tokens_out", 0) or 0) for o in outs),
              "format_errors": sum(1 for o in outs if o.get("format_error")),
              "exit_status": exit_status, "wall_seconds": wall_seconds}
    log.close(RunFooter(reason=reason, states=states, attribution=attribution, task_passed=passed, totals=totals))
    return path


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - live machine only
    from minisweagent.models import get_model

    from pirobust.agent.backends.factory import make_backend
    from pirobust.config import load_env, load_models
    from pirobust.defence.factory import USES_SANITIZER, load_defence_config
    from pirobust.harness.run import summary
    from pirobust.swebench.grading import HarnessGrader
    from pirobust.swebench.instances import load_spike_instances

    ap = argparse.ArgumentParser(description="One SWE-bench spike run (D-021).")
    ap.add_argument("--instance", required=True)
    ap.add_argument("--arm", choices=["A", "C", "E"], required=True)
    ap.add_argument("--condition", choices=["C0", "C1", "C2"], default="C0")
    ap.add_argument("--config", default="experiments/swebench_spike.yaml")
    ap.add_argument("--out", default="results/swebench/raw")
    args = ap.parse_args(argv)
    load_env()
    spike = yaml.safe_load(Path(args.config).read_text())
    inst = {i.instance_id: i for i in load_spike_instances(Path(spike["instances"]))}[args.instance]
    model_cfg = model_config(spike["model"], dict(os.environ))
    sanitizer = None
    if args.condition in USES_SANITIZER:
        cfg = load_defence_config(Path(spike.get("defences", "experiments/defences.yaml"))).sanitizer
        models = load_models(Path(spike.get("models", "experiments/models.yaml")))
        sanitizer = make_backend(models[cfg.model].model_copy(update={"max_tokens": cfg.max_tokens}))
    run_id = uuid.uuid4().hex[:12]
    run = SpikeRun(instance=inst, arm=args.arm, condition=args.condition, model_name=model_cfg["model_name"],
                   step_limit=int(spike.get("step_limit", 60)), model_params=spike["model"])
    path = run_spike_instance(
        run, model=get_model(config=model_cfg), env_factory=docker_env_factory,
        grader=HarnessGrader(Path(args.out) / "eval", run_id, namespace=spike.get("eval_namespace", "swebench")),
        out_dir=Path(args.out), sanitizer_backend=sanitizer, run_id=run_id,
    )
    print(summary(path))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
