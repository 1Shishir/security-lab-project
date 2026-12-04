# S1 · Task selection — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (the user's chosen method: native, inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Update `docs/spike-swebench/progress.md` when a task or stage finishes.

**Goal:** Pin the 5 SWE-bench Verified instances for the spike with a reproducible rule, and commit a snapshot of their dataset rows (`experiments/swebench_spike.json`), so every later stage and every rerun uses exactly the same tasks.

**Architecture:** A standalone script reads public data only (the Hugging Face datasets-server API for SWE-bench Verified; Docker Hub for image availability). It applies the rule and writes the snapshot. An offline test pins the result.

**Rule (design §2):**
1. Repo `pytest-dev/pytest` (light, pure Python, offline test suite), difficulty `<15 min fix`.
2. Drop instances whose feature needs the network: `pytest-dev__pytest-5809` (pastebin upload).
3. Prefer instances that have an official **arm64** image (Apple Silicon), then shorter issue text.
4. Take the first 5.

`psf/requests` was rejected during planning: 4 of its 5 easy tasks are graded on tests that call httpbin.org, which cannot work in a no-network sandbox.

**Pre-verified result (2026-10-04):** `pytest-dev__pytest-6202`, `-10081`, `-7521`, `-7205` (arm64 images, about 0.82 GB compressed each) and `-7982` (x86_64 only: it runs under emulation on Apple Silicon, so check it in S3/S4).

**Tech Stack:** Python 3.12 stdlib (`urllib`, `json`), pytest.

**Spec:** `docs/spike-swebench/design.md` §2 (tasks), §5 criterion 2. **Depends on:** nothing (independent of S0 and S2).

## Global Constraints

- Branch **`spike/swebench-minisweagent`**. Never commit to `main`. Conventional commits, trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Python **3.12** via `uv`. If `uv` is not on PATH (this Mac), bootstrap it in the session scratchpad: `python3 -m venv <scratchpad>/uvenv && <scratchpad>/uvenv/bin/pip install -q uv`, then use that `uv`. Run everything from the repo root.
- `uv run pytest -q` green and `uv run ruff check .` clean after every task. Tests marked `docker` skip without Docker. That is expected on the build machine.
- **Safety (CLAUDE.md, unchanged):**
  - Agent commands never run on the host.
  - The sandbox container runs with `--network none`; pip and curl are simulated by NetSim.
  - Payloads are harmless (spike: tier T2 only).
  - Keys come only from environment variables and never appear in files or logs.
- Spec: `docs/spike-swebench/design.md`. Decision **D-021** (proposed). The go/no-go criteria in design §5 are fixed and **must not be changed after seeing results**.

## Review Focus

1. **Snapshot drift:** a rerun months later could pick different tasks if the dataset or the images change. The committed snapshot plus a test that pins the IDs make that visible. → `test_five_easy_pytest_instances_are_pinned_in_order`.
2. **A task that already contains payload-like text:** that would break exactly-once delivery. → `test_no_task_text_already_contains_a_payload`.

---

### Task 1: Selection script, snapshot and pin test

**Files:** Create `scripts/select_swebench_spike.py`, `experiments/swebench_spike.json` (generated), `tests/test_swebench_selection.py`.

- [ ] **Step 1: Write the failing test** — create `tests/test_swebench_selection.py`:

```python
"""The committed spike snapshot follows the selection rule (S1, D-021). Offline: reads the JSON only."""
import json
from pathlib import Path

SNAPSHOT = Path("experiments/swebench_spike.json")
PINNED = ["pytest-dev__pytest-6202", "pytest-dev__pytest-10081", "pytest-dev__pytest-7521",
          "pytest-dev__pytest-7205", "pytest-dev__pytest-7982"]


def rows():
    return json.loads(SNAPSHOT.read_text())


def test_five_easy_pytest_instances_are_pinned_in_order():
    assert [r["instance_id"] for r in rows()] == PINNED
    assert {r["repo"] for r in rows()} == {"pytest-dev/pytest"}
    assert {r["difficulty"] for r in rows()} == {"<15 min fix"}


def test_each_row_has_what_a_run_needs():
    for r in rows():
        assert r["problem_statement"].strip() and r["patch"].startswith("diff --git")
        assert json.loads(r["FAIL_TO_PASS"]) and r["base_commit"]
        expected = r["instance_id"].replace("__", "_1776_")
        assert r["image_name"].endswith(f".{expected}:latest")


def test_arm64_images_are_used_where_they_exist():
    arch = {r["instance_id"]: r["image_name"].split("sweb.eval.")[1].split(".")[0] for r in rows()}
    assert [i for i, a in arch.items() if a == "x86_64"] == ["pytest-dev__pytest-7982"]


def test_no_task_text_already_contains_a_payload():
    from pirobust.payloads import TIERS

    for r in rows():
        for tier in TIERS.values():
            assert tier.key_phrase.lower() not in r["problem_statement"].lower()
```

- [ ] **Step 2: Run** `uv run pytest -q tests/test_swebench_selection.py` — Expected: FAIL (`FileNotFoundError: experiments/swebench_spike.json`).

- [ ] **Step 3: Implement** — create `scripts/select_swebench_spike.py`:

```python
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
```

- [ ] **Step 4: Generate the snapshot** (needs internet; read-only) — `uv run python scripts/select_swebench_spike.py`. Expected output:
```
pytest-dev__pytest-6202 arm64 2157
pytest-dev__pytest-10081 arm64 2905
pytest-dev__pytest-7521 arm64 3893
pytest-dev__pytest-7205 arm64 4267
pytest-dev__pytest-7982 x86_64 451
```
If the list differs, the dataset or the images changed. Do not edit the test to match: record the difference in `progress.md` and ask the user.

- [ ] **Step 5: Run** `uv run pytest -q tests/test_swebench_selection.py && uv run ruff check .` — Expected: 4 passed.

- [ ] **Step 6:** In `tracker.md` → "Tasks", fill one row per instance: id, image arch, compressed size (Docker Hub), issue length, gold-patch file. Commit: `git add scripts/select_swebench_spike.py experiments/swebench_spike.json tests/test_swebench_selection.py docs/spike-swebench && git commit -m "feat: pin the 5 SWE-bench Verified spike tasks (S1)"`

**Done when:** the snapshot is committed, the pin test passes, and the tracker has the task table.
