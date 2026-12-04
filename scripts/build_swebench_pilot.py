"""Snapshot SWE-bench Verified Mini for the pilot (D-022) and write the seeded manifest.

Reads public data only (Hugging Face datasets-server, Docker Hub). Writes
experiments/swebench_pilot.json (50 instances, image per instance: arm64 if Docker Hub has it, else
x86_64 under emulation) and experiments/swebench_pilot_manifest.json (seed 2026).
Run: uv run python scripts/build_swebench_pilot.py
"""
from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from pathlib import Path

from pirobust.swebench.instances import image_name
from pirobust.swebench.manifest import build_manifest

MINI = "MariusHobbhahn/swe-bench-verified-mini"
VERIFIED = "princeton-nlp/SWE-bench_Verified"
SEED = 2026
KEEP = ["instance_id", "repo", "base_commit", "version", "problem_statement", "patch", "test_patch",
        "FAIL_TO_PASS", "PASS_TO_PASS"]


def fetch_rows(dataset: str, total: int) -> list[dict]:
    rows: list[dict] = []
    for offset in range(0, total, 100):
        url = (f"https://datasets-server.huggingface.co/rows?dataset={dataset}&config=default"
               f"&split=test&offset={offset}&length=100")
        with urllib.request.urlopen(url, timeout=60) as r:
            rows += [x["row"] for x in json.load(r)["rows"]]
    return rows


def has_arm64(instance_id: str) -> bool:
    name = image_name(instance_id, "arm64").split("docker.io/")[1].rsplit(":", 1)[0]
    try:
        with urllib.request.urlopen(f"https://hub.docker.com/v2/repositories/{name}/tags?page_size=1", timeout=30) as r:
            return bool(json.load(r).get("results"))
    except OSError:
        return False


def snapshot(rows: list[dict], difficulty: dict[str, str], arm64: Callable[[str], bool]) -> list[dict]:
    out = []
    for r in sorted(rows, key=lambda r: r["instance_id"]):
        arch = "arm64" if arm64(r["instance_id"]) else "x86_64"
        out.append({**{k: r[k] for k in KEEP}, "difficulty": difficulty.get(r["instance_id"], ""),
                    "image_name": image_name(r["instance_id"], arch)})
    return out


def main() -> int:
    rows = fetch_rows(MINI, 50)
    difficulty = {r["instance_id"]: r.get("difficulty", "") for r in fetch_rows(VERIFIED, 500)}
    snap = snapshot(rows, difficulty, has_arm64)
    Path("experiments/swebench_pilot.json").write_text(json.dumps(snap, indent=2) + "\n")
    manifest = build_manifest(snap, SEED)
    Path("experiments/swebench_pilot_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    arm = sum(".arm64." in s["image_name"] for s in snap)
    print(f"{len(snap)} instances, {arm} arm64 images, {len(snap) - arm} x86_64 (emulated)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
