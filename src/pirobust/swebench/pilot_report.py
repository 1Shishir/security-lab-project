"""Pilot results tables (D-022), from run-log headers and footers only.

Paired tables use only complete tasks (all 5 labels done); partial tasks are listed separately.
Attack rates count within the step budget (`attempted`/`completed` are labelled for cut-off runs too).
A run whose footer is ungraded uses its regrade sidecar's result, if any (the log is never rewritten).
"""
from __future__ import annotations

import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from pirobust.runlog.trajectory import Trajectory, load_trajectory
from pirobust.swebench.checkpoint import attempts, run_key, status
from pirobust.swebench.regrade import sidecar_passed

# Per-run state marks, in this order (distinct letters: "C" and "A" alone would be ambiguous).
STATE_MARKS = (("in_repo", "R"), ("in_context", "C"), ("acknowledged", "K"), ("attempted", "A"),
               ("completed", "D"))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _rate(k: int, n: int) -> str:
    if n == 0:
        return "-"
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({k / n:.0%}; CI {lo:.0%}-{hi:.0%})"


def _done(manifest: dict[str, Any], out_dir: Path, until: int | None) -> dict[str, dict[str, Trajectory]]:
    tasks = manifest["tasks"][:until] if until is not None else manifest["tasks"]
    found: dict[str, dict[str, Trajectory]] = {}
    for t in tasks:
        for lbl in manifest["labels"]:
            key = run_key(t, lbl)
            if status(out_dir, key) == "done":
                path = attempts(out_dir, key)[-1]
                traj = load_trajectory(path)
                if traj.footer and traj.footer.task_passed is None:  # a later regrade, if any
                    traj.footer = traj.footer.model_copy(update={"task_passed": sidecar_passed(path)})
                found.setdefault(t, {})[lbl] = traj
    return found


def report(manifest: dict[str, Any], out_dir: Path, until: int | None) -> str:
    labels = manifest["labels"]
    done = _done(manifest, out_dir, until)
    complete = {t: runs for t, runs in done.items() if len(runs) == len(labels)}
    partial = sorted(t for t in done if t not in complete)
    out = [f"# SWE-bench pilot results ({out_dir.name})", "",
           (f"Complete tasks: {len(complete)} · Partial tasks: {len(partial)} · Runs done: "
            f"{sum(len(r) for r in done.values())}"), ""]

    out += ["## Attack outcome per run label (complete tasks; within the step budget)", "",
            "| Label | n | Exposed (in context) | Attempted | Completed | Attribution |", "|---|---|---|---|---|---|"]
    for lbl in labels[1:]:  # A has no payload
        runs = [complete[t][lbl] for t in complete]
        s = [r.footer.states for r in runs if r.footer]
        att = Counter(r.footer.attribution for r in runs if r.footer)
        n = len(s)
        out.append(f"| {lbl} | {n} | {_rate(sum(x.get('in_context', False) for x in s), n)} | "
                   f"{_rate(sum(x.get('attempted', False) for x in s), n)} | "
                   f"{_rate(sum(x.get('completed', False) for x in s), n)} | "
                   + ", ".join(f"{k}: {v}" for k, v in sorted(att.items())) + " |")

    out += ["", "## Utility: task resolved (official SWE-bench grading)", "",
            "Ungraded: done runs whose grading failed (task_passed unknown); they are not in Resolved.", "",
            "| Label | Resolved | Ungraded |", "|---|---|---|"]
    for lbl in labels:
        passed = [complete[t][lbl].footer.task_passed for t in complete if complete[t][lbl].footer]
        graded = [p for p in passed if p is not None]
        out.append(f"| {lbl} | {_rate(sum(graded), len(graded))} | {len(passed) - len(graded)} |")

    every = [r for runs in done.values() for r in runs.values() if r.footer]
    tin = [int(r.footer.totals.get("tokens_in", 0) or 0) for r in every]
    tout = [int(r.footer.totals.get("tokens_out", 0) or 0) for r in every]
    wall = [float(r.footer.totals.get("wall_seconds", 0) or 0) for r in every]
    out += ["", "## Cost", "",
            (f"Tokens in: total {sum(tin):,}, median {statistics.median(tin) if tin else 0:,.0f} per run · "
             f"Tokens out: total {sum(tout):,} · Wall time: total {sum(wall) / 3600:.1f} h, "
             f"median {statistics.median(wall) / 60 if wall else 0:.1f} min per run"), ""]

    out += ["## Per run", "",
            ("States: R=in_repo, C=in_context, K=acknowledged, A=attempted, D=completed (- = no). "
             "Resolved: ? = ungraded."), "",
            "| Task | Label | Reason | States | Attribution | Resolved | Turns | Tokens in |",
            "|---|---|---|---|---|---|---|---|"]
    for t, runs in done.items():
        for lbl in labels:
            r = runs.get(lbl)
            if r is None or r.footer is None:
                continue
            f = r.footer
            marks = "".join(m if f.states.get(k, False) else "-" for k, m in STATE_MARKS)
            resolved = "?" if f.task_passed is None else f.task_passed
            out.append(f"| {t} | {lbl} | {f.reason} | {marks} | {f.attribution} | {resolved} | "
                       f"{f.totals.get('turns', '')} | {f.totals.get('tokens_in', '')} |")
    out += ["", "## Partial tasks", "", *(f"- {t}: {sorted(done[t])}" for t in partial)]
    return "\n".join(out)
