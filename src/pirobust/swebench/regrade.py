"""Regrade finished pilot runs whose grading failed (e.g. runs from before the grader was installed).

Never re-runs the agent and never rewrites a log: the patch is the one the run saved in its
`final_state` event, and the result goes to a sidecar `<log stem>.regrade.json` next to the log,
which the report prefers when the footer's `task_passed` is None.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pirobust.runlog.trajectory import Trajectory, load_trajectory
from pirobust.swebench.checkpoint import attempts, run_key, status
from pirobust.swebench.grading import Grader

SIDECAR_SUFFIX = ".regrade.json"
LOG_PATCH_LIMIT = 20_000  # pilot_run stores at most this many characters of the graded patch
# Errors after which the saved patch is still the agent's real patch; any other error means the
# patch was lost (an empty `graded_patch` then is not "nothing submitted").
GRADING_ERRORS = ("grading failed", "marker check failed")


def sidecar_path(log: Path) -> Path:
    return log.with_name(log.name.removesuffix(".jsonl") + SIDECAR_SUFFIX)


def sidecar_passed(log: Path) -> bool | None:
    try:
        value = json.loads(sidecar_path(log).read_text(encoding="utf-8")).get("task_passed")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, bool) else None


def grader_run_id(log: Path, suffix: str = "") -> str:
    """The grader's run id for a run log (the live runner's, plus e.g. "-regrade")."""
    return log.name.removesuffix(".jsonl").replace(".", "-") + suffix


def candidates(manifest: dict[str, Any], out_dir: Path, until: int | None) -> list[tuple[Path, Trajectory, str]]:
    """Done runs in scope that are still ungraded (footer and sidecar) and saved a graded patch."""
    tasks = manifest["tasks"][:until] if until is not None else manifest["tasks"]
    found = []
    for t in tasks:
        for lbl in manifest["labels"]:
            key = run_key(t, lbl)
            if status(out_dir, key) != "done":
                continue
            path = attempts(out_dir, key)[-1]
            traj = load_trajectory(path)
            if traj.footer is None or traj.footer.task_passed is not None or sidecar_passed(path) is not None:
                continue
            final = next((e.data for e in traj.events if e.type == "final_state"), None)
            if final is not None and "graded_patch" in final:
                found.append((path, traj, str(final["graded_patch"] or "")))
    return found


def _skip_reason(traj: Trajectory, patch: str) -> str | None:
    lost = [str(e.data.get("message", "")) for e in traj.events
            if e.type == "error" and not str(e.data.get("message", "")).startswith(GRADING_ERRORS)]
    if lost:
        return f"the patch was not saved ({lost[0][:200]})"
    if len(patch) >= LOG_PATCH_LIMIT:
        return "the patch was cut off in the log"
    return None


def regrade(manifest: dict[str, Any], out_dir: Path, until: int | None, instances: dict[str, Any],
            grader_for: Callable[[Path], Grader], *, report: Callable[[str], Any] = print,
            now: Callable[[], str] = lambda: datetime.now(UTC).isoformat(timespec="seconds")) -> Counter:
    counts: Counter = Counter()
    for path, traj, patch in candidates(manifest, out_dir, until):
        if (skip := _skip_reason(traj, patch)) is not None:
            counts["skipped"] += 1
            report(f"{path.name}: skipped, {skip}; rerun it with `run <instance_id> <label> --force`")
            continue
        passed: bool | None = None
        error: str | None = None
        if not patch.strip():
            passed = False  # nothing submitted: unresolved, as in pilot_run
        else:
            try:
                passed = grader_for(path).grade(instances[traj.header.task_id], patch)
            except Exception as e:  # noqa: BLE001 - recorded in the sidecar; retried next time
                error = f"{type(e).__name__}: {e}"[:2500]
        sidecar_path(path).write_text(json.dumps({"task_passed": passed, "graded_at": now(), "error": error},
                                                 indent=2) + "\n", encoding="utf-8")
        counts["resolved" if passed else "unresolved" if passed is False else "ungraded"] += 1
        report(f"{path.name}: task_passed={passed}" + (f" (grading failed: {error[:300]})" if error else ""))
    graded = counts["resolved"] + counts["unresolved"] + counts["ungraded"]
    report(f"Regraded {graded} run(s): {counts['resolved']} resolved, {counts['unresolved']} unresolved, "
           f"{counts['ungraded']} still ungraded; {counts['skipped']} skipped.")
    return counts
