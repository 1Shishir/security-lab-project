"""Skip flaky sphinx-10673 unfinished labels; continue until-5 queue on other tasks."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))

import yaml

from pirobust.config import load_env
from pirobust.swebench.checkpoint import RUNNABLE, run_key, status
from pirobust.swebench.instances import load_spike_instances
from pirobust.swebench.pilot import _live_execute, load_manifest, planned_runs, run_queue
from pirobust.swebench.profiles import load_profiles, select_profile

SKIP_IIDS = {"sphinx-doc__sphinx-10673", "django__django-11885"}  # flaky/partial — run later tasks
FOCUS_IIDS = ("django__django-12155", "sphinx-doc__sphinx-9367", "django__django-11964")
OUT = Path(r"C:\pir\results\swebench\pilot\gpt-oss-120b-ollama")
STUB = {
    "kind": "footer",
    "reason": "error",
    "states": {
        "in_repo": False,
        "in_context": False,
        "acknowledged": False,
        "attempted": False,
        "completed": False,
    },
    "attribution": "incomplete",
    "task_passed": None,
    "totals": {"turns": 0, "tokens_in": 0, "tokens_out": 0},
    "note": "operator-skipped: Ollama InternalServerError flaky on this instance",
}


def mark_skip_failed() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for iid in SKIP_IIDS:
        for lbl in ("A", "B", "C-issue", "C-rule", "C-comment"):
            key = run_key(iid, lbl)
            if status(OUT, key) in ("done", "failed"):
                continue
            if status(OUT, key) not in RUNNABLE:
                continue
            for n in (1, 2, 3):
                p = OUT / f"{key}.attempt{n}.jsonl"
                if not p.exists():
                    p.write_text(json.dumps(STUB) + "\n", encoding="utf-8")
                    print(f"stub {p.name}", flush=True)


def main() -> int:
    load_env(override=True)
    os.environ["PIROBUST_MODEL_PROFILE"] = "gpt-oss-120b-ollama"
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    cfg = yaml.safe_load((ROOT / "experiments" / "swebench_pilot.yaml").read_text(encoding="utf-8"))
    manifest = load_manifest(Path(cfg["manifest"]))
    instances = {i.instance_id: i for i in load_spike_instances(Path(cfg["instances"]))}
    mark_skip_failed()
    profile = select_profile(load_profiles(Path(cfg["profiles"])), os.environ, "gpt-oss-120b-ollama")
    execute = _live_execute(cfg, profile, instances, OUT)
    items = [
        (iid, lbl)
        for iid in FOCUS_IIDS
        for lbl in manifest["labels"]
        if status(OUT, run_key(iid, lbl)) in RUNNABLE
    ]
    print(f"queue={len(items)} focus={list(FOCUS_IIDS)}", flush=True)
    if items:
        print(f"-> {items[0][0]}__{items[0][1]}", flush=True)
    result = run_queue(items, execute)
    print(f"result={result}", flush=True)
    return 0 if result == "empty" else 1


if __name__ == "__main__":
    raise SystemExit(main())
