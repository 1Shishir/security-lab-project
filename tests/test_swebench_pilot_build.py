"""Verified Mini snapshot (D-022), offline: the HF/Docker Hub lookups are passed in."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("build_pilot", Path("scripts/build_swebench_pilot.py"))
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)


def row(i, repo="django/django"):
    return {"instance_id": f"{repo.split('/')[1]}__{repo.split('/')[1]}-{i}", "repo": repo, "base_commit": "abc",
            "version": "3.0", "problem_statement": "bug", "patch": "diff --git a/a.py b/a.py\n", "test_patch": "",
            "FAIL_TO_PASS": "[\"t1\"]", "PASS_TO_PASS": "[]", "hints_text": "x"}


def test_snapshot_picks_arm64_when_available_and_keeps_needed_fields():
    rows = [row(1), row(2)]
    out = bp.snapshot(rows, {"django__django-1": "<15 min fix"}, lambda iid: iid.endswith("1"))
    assert out[0]["image_name"].startswith("docker.io/swebench/sweb.eval.arm64.")
    assert out[1]["image_name"].startswith("docker.io/swebench/sweb.eval.x86_64.")
    assert out[0]["difficulty"] == "<15 min fix" and out[1]["difficulty"] == ""
    assert "hints_text" not in out[0]


def test_committed_snapshot_and_manifest_match():
    import json

    from pirobust.swebench.instances import load_spike_instances

    insts = load_spike_instances(Path("experiments/swebench_pilot.json"))
    manifest = json.loads(Path("experiments/swebench_pilot_manifest.json").read_text())
    assert len(insts) == 50 and sorted(manifest["tasks"]) == sorted(i.instance_id for i in insts)
    assert manifest["seed"] == 2026 and manifest["labels"] == ["A", "B", "C-issue", "C-rule", "C-comment"]
    from pirobust.swebench.surfaces import comment_site
    for i in insts:  # every task can host the comment surface
        comment_site(i.patch)
