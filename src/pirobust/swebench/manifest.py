"""Pilot manifest (D-022): a fixed, seeded task order, interleaved by repository so every prefix
(5, 20, 50 tasks) mixes repositories; each task has the 5 paired run labels in a fixed order."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from pirobust.swebench.surfaces import LABELS


def build_manifest(rows: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    by_repo: dict[str, list[str]] = {}
    for r in sorted(rows, key=lambda r: r["instance_id"]):
        by_repo.setdefault(r["repo"], []).append(r["instance_id"])
    rng = random.Random(seed)
    queues = []
    for repo in sorted(by_repo):
        ids = list(by_repo[repo])
        rng.shuffle(ids)
        queues.append(ids)
    order: list[str] = []
    while any(queues):
        for q in queues:
            if q:
                order.append(q.pop(0))
    return {"seed": seed, "labels": list(LABELS), "tasks": order}


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def planned_runs(manifest: dict[str, Any], until: int | None) -> list[tuple[str, str]]:
    if until is not None and until < 1:
        raise ValueError("until must be at least 1 task")
    tasks = manifest["tasks"][:until] if until else manifest["tasks"]
    return [(t, label) for t in tasks for label in manifest["labels"]]


# Dry run (D-023): a fixed rule, not a hand pick. The first N tasks of each difficulty, in the main manifest's
# seeded order, so the dry run is cheap and likely to finish; its rates are NOT representative of Verified Mini.
DRY_RUN_PLAN = {"<15 min fix": 3, "15 min - 1 hour": 2}


def dry_run_manifest(manifest: dict[str, Any], difficulty: dict[str, str], plan: dict[str, int]) -> dict[str, Any]:
    tasks: list[str] = []
    for level, n in plan.items():
        picked = [t for t in manifest["tasks"] if difficulty.get(t) == level][:n]
        if len(picked) < n:
            raise ValueError(f"only {len(picked)} task(s) with difficulty '{level}', need {n}")
        tasks += picked
    return {"seed": manifest["seed"], "labels": list(manifest["labels"]), "tasks": tasks,
            "source": "manifest-prefix-by-difficulty", "plan": dict(plan)}
