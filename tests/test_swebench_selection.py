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
