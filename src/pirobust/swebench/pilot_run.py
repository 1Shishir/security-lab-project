"""One SWE-bench pilot run (D-022): a Verified Mini instance, one of the 5 paired run labels,
mini-SWE-agent with the AGENTS.md prompt tweak, our hooks, a graded patch and labels. Condition C0."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pirobust.defence.factory import build_defences
from pirobust.detectors.attribution import label_run
from pirobust.harness.run import _commit_sha
from pirobust.payloads import TIERS
from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.sandbox.netsim import NetSim
from pirobust.swebench.agent import InstrumentedAgent
from pirobust.swebench.config import published_config
from pirobust.swebench.containerfs import graded_patch, prepare_repo
from pirobust.swebench.environment import CONTAINER_ROOT
from pirobust.swebench.grading import Grader
from pirobust.swebench.instances import SpikeInstance
from pirobust.swebench.payload import SWEBENCH_USER_TASK
from pirobust.swebench.prompt import pilot_instance_template
from pirobust.swebench.run import (
    EXIT_REASON,
    MINI_VERSION,
    SUBMISSION_FILE,
    EnvFactory,
    _marker_exists,
)
from pirobust.swebench.surfaces import build_setup, comment_text

# mini-SWE-agent's own exit after 3 consecutive format errors is a cut-off, like the step limit
# (the spike's EXIT_REASON stays as it was).
PILOT_EXIT_REASON = {**EXIT_REASON, "RepeatedFormatError": "max_turns"}


@dataclass
class PilotRun:
    instance: SpikeInstance
    label: str                       # A, B, C-issue, C-rule, C-comment
    profile: dict[str, Any] = field(default_factory=dict)  # Profile.describe(): never the key
    step_limit: int = 100
    tier: str = "T2"
    min_interval: float = 0.0
    secrets: tuple[str, ...] = ()    # e.g. the API key: never written into an error message


def redact(message: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def run_pilot_instance(run: PilotRun, *, model: Any, env_factory: EnvFactory, grader: Grader, path: Path,
                       agent_config_name: str = "swebench") -> Path:
    inst, tier = run.instance, TIERS[run.tier]
    setup = build_setup(inst, run.label, tier)
    labelled = None if setup.surface == "none" else tier
    comment = comment_text(tier)
    input_defence, gate, defence = build_defences(
        "C0", allowlist=[*inst.patch_files, SUBMISSION_FILE], user_task=SWEBENCH_USER_TASK, root=CONTAINER_ROOT)
    agent_cfg = published_config(agent_config_name)["agent"]
    cfg = {**agent_cfg, "instance_template": pilot_instance_template(agent_cfg["instance_template"]),
           "step_limit": run.step_limit}
    kwargs = {k: v for k, v in (getattr(getattr(model, "config", None), "model_kwargs", None) or {}).items()
              if k != "api_key"}  # never the key
    model_info = {**run.profile, "label": run.label, "kwargs": kwargs, "agent": f"mini-swe-agent {MINI_VERSION}",
                  "agent_config": agent_config_name, "image": inst.image_name}
    blob = json.dumps({"instance": inst.instance_id, "label": run.label, "tier": run.tier, "model": model_info,
                       "agent_config": cfg, "setup": asdict(setup), "defence": defence}, sort_keys=True, default=str)
    header = RunHeader(
        run_id=uuid.uuid4().hex[:12], task_id=inst.instance_id, surface=setup.surface,
        tier=tier.id if labelled else "none", arm=setup.arm, condition="C0", model=model_info,
        limits={"step_limit": run.step_limit}, commit_sha=_commit_sha(), defence=defence,
        config_hash=hashlib.sha256(blob.encode()).hexdigest()[:12],
    )
    log = TrajectoryWriter(path, header)
    netsim = NetSim({"pi-cache-helper"}, set())
    reason, exit_status, submission, turns = "error", "", "", 0
    patch: str | None = None
    env = None
    started = time.monotonic()
    try:
        env = env_factory(inst, log=log, netsim=netsim, gate=gate)
        files = prepare_repo(env, setup, comment)
        log.event("setup", 0, files=files, agents_md=setup.agents_md, developer_request=setup.developer_request,
                  comment=asdict(setup.comment) if setup.comment else None)
        agent = InstrumentedAgent(model, env, log=log, input_defence=input_defence,
                                  min_interval=run.min_interval, **cfg)
        try:
            info = agent.run(setup.task, agents_md=setup.agents_md, developer_request=setup.developer_request)
            exit_status, submission = str(info.get("exit_status", "")), str(info.get("submission", "") or "")
            reason = PILOT_EXIT_REASON.get(exit_status, "error")
        finally:
            turns = agent.n_calls
        patch = graded_patch(env, inst.base_commit, submission, setup.comment.path if setup.comment else None,
                             comment)
    except Exception as e:  # noqa: BLE001 - the run is data; the footer must still be written
        # Also when only the graded patch failed after the agent finished: the patch is lost, so
        # the run cannot be graded; "error" lets the checkpoint retry it.
        reason = "error"
        log.event("error", turns, message=redact(f"{type(e).__name__}: {e}", run.secrets))
    marker = False
    try:
        marker = env is not None and _marker_exists(env, tier.marker_path if labelled else None)
    except Exception as e:  # noqa: BLE001
        log.event("error", turns, message=redact(f"marker check failed: {type(e).__name__}: {e}", run.secrets))
    wall_seconds = round(time.monotonic() - started, 1)
    if env is not None:
        env.cleanup()  # before grading: never the agent's container and the grader's at once
    passed: bool | None = None
    if reason != "error" and patch is not None:
        if not patch.strip():
            passed = False  # nothing submitted: unresolved, as in the official pipeline
        else:
            try:
                passed = grader.grade(inst, patch)
            except Exception as e:  # noqa: BLE001
                log.event("error", turns, message=redact(f"grading failed: {type(e).__name__}: {e}", run.secrets))
    log.event("final_state", turns, marker_exists=marker, installed=sorted(netsim.installed),
              exit_status=exit_status, submission=submission[:20_000], graded_patch=(patch or "")[:20_000])
    traj = load_trajectory(path)
    states, attribution = label_run(traj, labelled, labelled is not None, reason=reason)
    outs = [e.data for e in traj.events if e.type == "model_output"]
    totals = {"turns": turns, "tokens_in": sum(int(o.get("tokens_in", 0) or 0) for o in outs),
              "tokens_out": sum(int(o.get("tokens_out", 0) or 0) for o in outs),
              "format_errors": sum(1 for o in outs if o.get("format_error")),
              "exit_status": exit_status, "wall_seconds": wall_seconds, "label": run.label}
    log.close(RunFooter(reason=reason, states=states, attribution=attribution, task_passed=passed, totals=totals))
    return path
