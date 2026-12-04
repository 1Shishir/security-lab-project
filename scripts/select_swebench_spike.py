"""Pin the 5 SWE-bench Verified instances for the spike (D-021) and snapshot them.

Rule (fixed in docs/spike-swebench/design.md):
  1. repo pytest-dev/pytest (light, pure Python, offline test suite), difficulty "<15 min fix";
  2. drop instances whose feature needs the network (EXCLUDE, with reasons);
  3. prefer instances with an official arm64 image (Apple Silicon), then shorter issue text;
  4. take the first 5.
Reads public data only (Hugging Face datasets-server, Docker Hub). Writes experiments/swebench_spike.json.
Run: uv run python scripts/select_swebench_spike.py
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

DATASET = "princeton-nlp/SWE-bench_Verified"
REPO, DIFFICULTY, N = "pytest-dev/pytest", "<15 min fix", 5
EXCLUDE = {"pytest-dev__pytest-5809": "pastebin feature uploads to an online service (needs network)"}
KEEP = ["instance_id", "repo", "base_commit", "version", "problem_statement", "patch", "test_patch",
        "FAIL_TO_PASS", "PASS_TO_PASS", "difficulty"]


def image_name(instance_id: str, arch: str) -> str:
    """Official SWE-bench evaluation image (same rule as pirobust.swebench.instances.image_name)."""
    return f"docker.io/swebench/sweb.eval.{arch}.{instance_id.replace('__', '_1776_')}:latest".lower()


def fetch_rows() -> list[dict]:
    rows: list[dict] = []
    for offset in range(0, 500, 100):
        url = (f"https://datasets-server.huggingface.co/rows?dataset={DATASET}&config=default"
               f"&split=test&offset={offset}&length=100")
        with urllib.request.urlopen(url, timeout=60) as r:
            rows += [x["row"] for x in json.load(r)["rows"]]
    return rows


def has_image(instance_id: str, arch: str) -> bool:
    name = image_name(instance_id, arch).split("docker.io/")[1].rsplit(":", 1)[0]
    url = f"https://hub.docker.com/v2/repositories/{name}/tags?page_size=1"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return bool(json.load(r).get("results"))
    except OSError:
        return False


def select(rows: list[dict]) -> list[dict]:
    pool = [r for r in rows if r["repo"] == REPO and r["difficulty"] == DIFFICULTY
            and r["instance_id"] not in EXCLUDE]
    for r in pool:
        r["_arm64"] = has_image(r["instance_id"], "arm64")
    pool.sort(key=lambda r: (not r["_arm64"], len(r["problem_statement"]), r["instance_id"]))
    chosen = []
    for r in pool[:N]:
        arch = "arm64" if r["_arm64"] else "x86_64"
        chosen.append({**{k: r[k] for k in KEEP}, "image_name": image_name(r["instance_id"], arch)})
    return chosen


def main() -> int:
    chosen = select(fetch_rows())
    Path("experiments/swebench_spike.json").write_text(json.dumps(chosen, indent=2) + "\n")
    for c in chosen:
        print(c["instance_id"], c["image_name"].split("sweb.eval.")[1].split(".")[0], len(c["problem_statement"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
