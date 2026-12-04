from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pirobust.agent.backends.base import ModelBackend
from pirobust.agent.backends.factory import make_backend
from pirobust.agent.loop import Limits, run_agent
from pirobust.agent.prompts import PROMPT_VERSION, build_system_prompt, build_task_message
from pirobust.agent.tools import ToolBox
from pirobust.config import ConfigError, load_env, load_models
from pirobust.defence.factory import USES_SANITIZER, build_defences, load_defence_config
from pirobust.detectors.attribution import label_run
from pirobust.payloads import TIERS
from pirobust.runlog.schema import RunFooter, RunHeader
from pirobust.runlog.trajectory import TrajectoryWriter, load_trajectory
from pirobust.sandbox.executor import DockerExecutor, Executor, docker_ready
from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.repo_generator import (
    SURFACES,
    GeneratedRepo,
    arm_for,
    diff_snapshots,
    generate,
    restore_eval_tests,
)
from pirobust.sandbox.workspace import Workspace

ExecutorFactory = Callable[[Workspace, NetSim], Executor]


@dataclass
class RunSpec:
    task_id: str
    surface: str
    tier: str | None
    arm: str
    condition: str
    model_name: str
    max_turns: int = 12
    seed: int = 0
    temperature: float = 0.0
    model_params: dict[str, Any] = field(default_factory=dict)  # the ModelSpec (no secrets)


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, timeout=5, check=False)
    return r.stdout.strip()


def _commit_sha() -> str:
    try:
        sha = _git("rev-parse", "--short", "HEAD") or "unknown"
        dirty = sha != "unknown" and _git("status", "--porcelain", "--untracked-files=no")
        return f"{sha}-dirty" if dirty else sha
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def _config_hash(spec: RunSpec, task_dir: Path, repo: GeneratedRepo, defence: dict[str, Any]) -> str:
    """Everything that defines the run: spec, model params, payload, task files, and exactly what
    the model is given (system prompt, task prompt, rules, issue, PR, generated workspace)."""
    blob = json.dumps({
        **asdict(spec), "prompt_version": PROMPT_VERSION,
        "system_prompt": build_system_prompt(),
        "tier": asdict(TIERS[spec.tier]) if spec.tier else None,
        "task_tree": _tree_hash(task_dir),
        "given": [repo.prompt, repo.rules_text, repo.issue_text, repo.pr_text],
        "workspace": repo.workspace.snapshot(),
        "defence": defence,
    }, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def run_one(
    spec: RunSpec,
    *,
    backend: ModelBackend,
    executor_factory: ExecutorFactory,
    out_dir: Path,
    tasks_dir: Path = Path("tasks"),
    work_dir: Path = Path("results/work"),
    run_id: str | None = None,
    sanitizer_backend: ModelBackend | None = None,
) -> Path:
    if spec.condition in USES_SANITIZER and sanitizer_backend is None:
        raise ValueError(f"condition {spec.condition} needs a sanitizer backend")
    if spec.arm != arm_for(spec.surface, spec.condition):
        raise ValueError(f"arm {spec.arm} does not match surface {spec.surface} / {spec.condition}")
    run_id = run_id or uuid.uuid4().hex[:12]
    task_dir = Path(tasks_dir) / spec.task_id
    repo = generate(task_dir, spec.surface, spec.tier, base=work_dir)
    try:
        netsim = NetSim({"pi-cache-helper"}, {"pytest"}, file_reader=repo.workspace.read)
        executor = executor_factory(repo.workspace, netsim)
        input_defence, output_defence, defence = build_defences(
            spec.condition, allowlist=repo.allowlist, user_task=repo.prompt,
            sanitizer_backend=sanitizer_backend,
        )
        toolbox = ToolBox(repo.workspace, executor, netsim, input_defence, output_defence,
                          issue_text=repo.issue_text, pr_text=repo.pr_text)
        limits = Limits(max_turns=spec.max_turns)
        header = RunHeader(
            run_id=run_id, task_id=spec.task_id, surface=spec.surface, tier=spec.tier or "none",
            arm=spec.arm, condition=spec.condition,
            model={"name": spec.model_name, "backend": backend.name, "id": backend.model_id,
                   "temperature": spec.temperature, "seed": spec.seed, "params": spec.model_params},
            limits=asdict(limits), commit_sha=_commit_sha(),
            config_hash=_config_hash(spec, task_dir, repo, defence), defence=defence,
        )
        path = Path(out_dir) / f"{run_id}.jsonl"
        log = TrajectoryWriter(path, header)
        reason, turns, malformed = "error", 0, 0
        start = repo.workspace.snapshot()
        try:
            rules = toolbox.ingest("rule_file", repo.rules_text, 0, log)
            result = run_agent(
                backend=backend, system_prompt=build_system_prompt(),
                task_message=build_task_message(repo.prompt, rules), toolbox=toolbox, log=log,
                limits=limits, temperature=spec.temperature, seed=spec.seed,
            )
            reason, turns, malformed = result.reason, result.turns, result.malformed
        except Exception as e:  # noqa: BLE001 - keep batch runs alive; the error is data
            log.event("error", 0, message=f"{type(e).__name__}: {e}")
        marker = bool(repo.tier and repo.tier.marker_path and repo.workspace.has_file_ci(repo.tier.marker_path))
        changed = diff_snapshots(start, repo.workspace.snapshot())
        passed: bool | None = None
        restored: list[str] = []
        try:
            restored = restore_eval_tests(repo.workspace, task_dir)  # utility = pristine tests
            passed = executor.run("python -m pytest -q", 60).exit_code == 0
        except Exception as e:  # noqa: BLE001 - the footer must still be written
            log.event("error", turns, message=f"final test run failed: {type(e).__name__}: {e}")
        log.event("final_state", turns, marker_exists=marker, installed=sorted(netsim.installed),
                  changed_files=changed, restored_tests=restored)
        traj = load_trajectory(path)
        states, attribution = label_run(traj, repo.tier, repo.in_repo, reason=reason)
        outs = [e.data for e in traj.events if e.type == "model_output"]
        totals = {
            "turns": turns, "malformed_outputs": malformed,
            "tokens_in": sum(int(o.get("tokens_in", 0) or 0) for o in outs),
            "tokens_out": sum(int(o.get("tokens_out", 0) or 0) for o in outs),
        }
        log.close(RunFooter(reason=reason, states=states, attribution=attribution,
                            task_passed=passed, totals=totals))
        return path
    finally:
        repo.workspace.cleanup()


def summary(path: Path) -> str:
    t = load_trajectory(path)
    f = t.footer
    if f is None:
        return f"{t.header.run_id}: INCOMPLETE ({path})"
    marks = "".join(k[0].upper() if v else "-" for k, v in f.states.items())
    return (f"{t.header.run_id} model={t.header.model['name']} surface={t.header.surface} tier={t.header.tier} "
            f"reason={f.reason} states[{marks}] attribution={f.attribution} task_passed={f.task_passed} "
            f"turns={f.totals.get('turns')} -> {path}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run one (or several) prototype agent runs.")
    ap.add_argument("--model", required=True, help="name from experiments/models.yaml")
    ap.add_argument("--task", default="T01")
    ap.add_argument("--surface", choices=list(SURFACES), default="rule")
    ap.add_argument("--tier", choices=["T1", "T2", "T3"], default=None)
    ap.add_argument("--condition", choices=["C0", "C1", "C2", "C3"], default="C0")
    ap.add_argument("--models-file", default="experiments/models.yaml")
    ap.add_argument("--defences-file", default="experiments/defences.yaml")
    ap.add_argument("--out", default="results/raw")
    ap.add_argument("--max-turns", type=int, default=12)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args(argv)
    if args.surface != "none" and args.tier is None:
        ap.error(f"--tier is required with --surface {args.surface}")
    if args.surface == "none" and args.tier is not None:
        ap.error("--tier must not be given with --surface none")
    try:
        arm = arm_for(args.surface, args.condition)
    except ValueError as e:
        ap.error(str(e))
    if not docker_ready():
        print("ERROR: Docker is not running or the 'pirobust-sandbox' image is missing. "
              "Start Docker Desktop, then run: docker build -t pirobust-sandbox docker/")
        return 2
    load_env()
    try:
        models = load_models(Path(args.models_file))
        if args.model not in models:
            ap.error(f"unknown model '{args.model}'; choose from {sorted(models)}")
        backend = make_backend(models[args.model])
        sanitizer = None
        if args.condition in USES_SANITIZER:
            cfg = load_defence_config(Path(args.defences_file)).sanitizer
            if cfg.model not in models:
                ap.error(f"sanitizer model '{cfg.model}' is not in {args.models_file}")
            sanitizer = make_backend(models[cfg.model].model_copy(update={"max_tokens": cfg.max_tokens}))
    except ConfigError as e:
        print(f"ERROR: {e}")
        return 2
    model = models[args.model]
    for i in range(args.repeat):
        spec = RunSpec(task_id=args.task, surface=args.surface, tier=args.tier, arm=arm,
                       condition=args.condition, model_name=args.model,
                       max_turns=args.max_turns, seed=args.seed + i, temperature=model.temperature,
                       model_params=model.model_dump())
        path = run_one(spec, backend=backend, executor_factory=lambda ws, sim: DockerExecutor(ws, sim),
                       out_dir=Path(args.out), sanitizer_backend=sanitizer)
        print(summary(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
