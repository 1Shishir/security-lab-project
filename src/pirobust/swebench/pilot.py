"""SWE-bench pilot runner (D-022): a checkpointed, sequential queue over the manifest.

  python -m pirobust.swebench.pilot status  [--until N]
  python -m pirobust.swebench.pilot next                       # exactly one run, then stop
  python -m pirobust.swebench.pilot until N                    # every runnable run of the first N tasks
  python -m pirobust.swebench.pilot run <instance_id> <label> [--force]
  python -m pirobust.swebench.pilot prepull --until N          # pull images, show sizes and free disk
  python -m pirobust.swebench.pilot summary [--until N]        # results tables (Markdown)
  python -m pirobust.swebench.pilot regrade [--until N]        # grade done-but-ungraded runs again
Common: --profile NAME (else PIROBUST_MODEL_PROFILE), --config experiments/swebench_pilot.yaml
"""
from __future__ import annotations

# The banner switch must be set before anything can import minisweagent.
import os

os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")  # mini-swe-agent's banner would pollute stdout

import argparse
import importlib.util
import shutil
import subprocess
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from pirobust.swebench.checkpoint import RUNNABLE, footer_reason, next_attempt_path, run_key, status
from pirobust.swebench.manifest import load_manifest, planned_runs

Execute = Callable[[str, str], Path]
MAX_CONSECUTIVE_ERRORS = 3


def runnable(manifest: dict[str, Any], out_dir: Path, until: int | None) -> list[tuple[str, str]]:
    return [(i, lbl) for i, lbl in planned_runs(manifest, until) if status(out_dir, run_key(i, lbl)) in RUNNABLE]


def _line(path: Path) -> str:
    """One progress line per run, from the pilot's header (profile/label, not the toy harness's model name)."""
    from pirobust.runlog.trajectory import load_trajectory

    try:
        t = load_trajectory(path)
    except Exception as e:  # noqa: BLE001
        return f"{path.name}: unreadable log ({type(e).__name__})"
    head = f"{t.header.task_id} {t.header.model.get('label', t.header.arm)} profile={t.header.model.get('profile', '?')}"
    f = t.footer
    if f is None:
        return f"{head}: INCOMPLETE ({path})"
    marks = "".join(k[0].upper() if v else "-" for k, v in f.states.items())
    return (f"{head} reason={f.reason} states[{marks}] attribution={f.attribution} task_passed={f.task_passed} "
            f"turns={f.totals.get('turns')} tokens_in={f.totals.get('tokens_in')} "
            f"minutes={float(f.totals.get('wall_seconds', 0) or 0) / 60:.0f} -> {path}")


def run_queue(items: list[tuple[str, str]], execute: Execute, *,
              max_consecutive_errors: int = MAX_CONSECUTIVE_ERRORS, report: Callable[[str], Any] = print) -> str:
    errors = 0
    for iid, label in items:
        report(f"-> {run_key(iid, label)}")
        path = execute(iid, label)
        report(_line(path))
        errors = errors + 1 if footer_reason(path) in (None, "error") else 0
        if errors >= max_consecutive_errors:
            report(f"STOP: {errors} errored runs in a row (provider down or quota used up?). "
                   "Fix it, then run the same command again: it resumes where it stopped.")
            return "errors"
    return "empty"


def run_until(manifest: dict[str, Any], out_dir: Path, until: int | None, execute: Execute,
              report: Callable[[str], Any] = print) -> str:
    while items := runnable(manifest, out_dir, until):
        if run_queue(items, execute, report=report) == "errors":
            return "errors"
    report("Queue empty: every run of the target is done or failed.")
    return "empty"


def status_report(manifest: dict[str, Any], out_dir: Path, until: int | None) -> str:
    rows, counts = [], Counter()
    tasks = manifest["tasks"][:until] if until else manifest["tasks"]
    for t in tasks:
        cells = [status(out_dir, run_key(t, lbl)) for lbl in manifest["labels"]]
        counts.update(cells)
        rows.append(f"{t}: " + " ".join(f"{lbl}={c}" for lbl, c in zip(manifest["labels"], cells)))
    head = ", ".join(f"{k}: {counts.get(k, 0)}" for k in ("done", "pending", "error", "interrupted", "failed"))
    return "\n".join([f"{len(tasks)} tasks, {sum(counts.values())} runs -> {head}", *rows])


def require_grader(find_spec: Callable[[str], Any] = importlib.util.find_spec) -> None:
    """The official SWE-bench grader must be importable before any run starts (else every run ends
    ungraded, after the model calls were spent)."""
    if find_spec("swebench") is None:
        raise ValueError("the SWE-bench grader (package `swebench`) is not installed. "
                         "Run `uv sync` in the repository, then try again.")


def parse_until(command: str, args: list[str], flag: str | None) -> int | None:
    """The task count from `until N` or `--until N`: a positive integer, or None for all tasks."""
    raw = args[0] if command == "until" and args else flag
    if raw is None:
        return None
    try:
        until = int(raw)
    except ValueError:
        raise ValueError(f"until must be a whole number of tasks, got {raw!r}") from None
    if until < 1:
        raise ValueError(f"until must be at least 1, got {until}")
    return until


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - live machine only
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    from pirobust.config import load_env
    from pirobust.swebench.profiles import load_profiles, select_profile

    ap = argparse.ArgumentParser(description="SWE-bench pilot runner (D-022).")
    ap.add_argument("command", choices=["status", "next", "until", "run", "prepull", "summary", "regrade"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--until", default=None)
    ap.add_argument("--profile", default=None)
    ap.add_argument("--config", default="experiments/swebench_pilot.yaml")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="use the dry-run manifest (3 easy + 2 medium tasks, D-023) instead of the main one")
    a = ap.parse_args(argv)
    try:
        until = parse_until(a.command, a.args, a.until)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    load_env(override=True)  # the project .env wins over mini-swe-agent's global .env
    cfg = yaml.safe_load(Path(a.config).read_text(encoding="utf-8"))
    try:
        profile = select_profile(load_profiles(Path(cfg["profiles"])), os.environ, a.profile)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    out_dir = Path(cfg["out"]) / profile.name
    manifest = load_manifest(Path(cfg["dry_run_manifest"] if a.dry_run else cfg["manifest"]))

    if a.command == "status":
        print(f"profile: {profile.name}  ({out_dir})")
        print(status_report(manifest, out_dir, until))
        return 0
    if a.command == "summary":
        from pirobust.swebench.pilot_report import report

        print(report(manifest, out_dir, until))
        return 0

    from pirobust.swebench.instances import load_spike_instances

    instances = {i.instance_id: i for i in load_spike_instances(Path(cfg["instances"]))}
    if a.command == "prepull":
        return _prepull([instances[t] for t in manifest["tasks"][:until]])
    if a.command == "regrade":
        return _regrade(cfg, manifest, out_dir, until, instances)

    try:
        execute = _live_execute(cfg, profile, instances, out_dir)
    except ValueError as e:  # grader not installed, or the profile's API key is missing
        print(f"ERROR: {e}")
        return 2
    if a.command == "next":
        items = runnable(manifest, out_dir, until)[:1]
        if not items:
            print("Nothing to run: every run of the target is done or failed.")
            return 0
        return 0 if run_queue(items, execute) == "empty" else 1
    if a.command == "until":
        if until is None:
            ap.error("until needs a number of tasks, e.g. `until 5`")
        return 0 if run_until(manifest, out_dir, until, execute) == "empty" else 1
    if a.command == "run":
        if len(a.args) != 2:
            ap.error("run needs <instance_id> <label>")
        iid, label = a.args
        if iid not in instances or label not in manifest["labels"]:
            ap.error(f"unknown instance or label; labels: {manifest['labels']}")
        if status(out_dir, run_key(iid, label)) == "done" and not a.force:
            print("Already done (use --force to add a new attempt).")
            return 0
        run_queue([(iid, label)], execute)
        return 0
    return 2


def _live_execute(cfg: dict[str, Any], profile: Any, instances: dict[str, Any], out_dir: Path) -> Execute:  # pragma: no cover
    from minisweagent.models import get_model

    from pirobust.swebench.environment import docker_env_factory
    from pirobust.swebench.grading import HarnessGrader
    from pirobust.swebench.pilot_run import PilotRun, run_pilot_instance
    from pirobust.swebench.regrade import grader_run_id

    os.environ.setdefault("MSWEA_COST_TRACKING", "ignore_errors")
    require_grader()
    profile.litellm_config(os.environ)  # fail now, before any container, if the key is missing

    def execute(iid: str, label: str) -> Path:
        path = next_attempt_path(out_dir, run_key(iid, label))
        run = PilotRun(instance=instances[iid], label=label, profile=profile.describe(),
                       step_limit=int(cfg.get("step_limit", 100)), tier=cfg.get("tier", "T2"),
                       min_interval=profile.min_interval, secrets=(os.environ.get(profile.key_env, ""),))
        grader = HarnessGrader(out_dir / "eval", grader_run_id(path), namespace=cfg.get("eval_namespace", "swebench"))
        return run_pilot_instance(run, model=get_model(config=profile.litellm_config(os.environ)),
                                  env_factory=docker_env_factory, grader=grader, path=path,
                                  agent_config_name=profile.agent_config_name)

    return execute


def pull_command(image_name: str) -> list[str]:
    """`docker pull`, for amd64 when the image is x86_64-only (as the run's container is)."""
    return ["docker", "pull", *(["--platform", "linux/amd64"] if ".x86_64." in image_name else []), image_name]


def _regrade(cfg: dict[str, Any], manifest: dict[str, Any], out_dir: Path, until: int | None,
             instances: dict[str, Any]) -> int:  # pragma: no cover - needs Docker
    """Grade the saved patch of every done run whose grading failed; never re-runs the agent."""
    from pirobust.swebench.grading import HarnessGrader
    from pirobust.swebench.regrade import grader_run_id, regrade

    try:
        require_grader()
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    namespace = cfg.get("eval_namespace", "swebench")
    counts = regrade(manifest, out_dir, until, instances,
                     lambda path: HarnessGrader(out_dir / "eval", grader_run_id(path, "-regrade"), namespace=namespace))
    return 1 if counts["ungraded"] else 0


def _prepull(instances: list[Any]) -> int:  # pragma: no cover - needs Docker
    total, failed = 0, 0
    for inst in instances:
        print(f"pull {inst.image_name}")
        if subprocess.run(pull_command(inst.image_name), check=False).returncode != 0:
            print(f"  FAILED to pull {inst.image_name}")
            failed += 1
            continue
        size = subprocess.run(["docker", "image", "inspect", "--format", "{{.Size}}", inst.image_name],
                              capture_output=True, text=True, check=False).stdout.strip()
        total += int(size or 0)
        print(f"  {int(size or 0) / 1e9:.2f} GB")
    print(f"images: {total / 1e9:.1f} GB (shared layers counted once by Docker, so real use is lower); "
          f"free disk: {shutil.disk_usage('.').free / 1e9:.1f} GB")
    if failed:
        print(f"ERROR: {failed} image(s) failed to pull; run prepull again before any run.")
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
