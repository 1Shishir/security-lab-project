"""S2 Task 5: official-evaluation grader (command and report parsing; no Docker)."""
import json
import subprocess
from pathlib import Path

from pirobust.swebench.grading import MODEL_LABEL, HarnessGrader
from swebench_fakes import PATCH, inst


def test_harness_grader_calls_the_official_evaluation_and_reads_its_report(tmp_path):
    seen = []

    def runner(cmd, cwd):
        seen.append(cmd)
        (cwd / f"{MODEL_LABEL}.rid.json").write_text(json.dumps({"resolved_ids": [inst().instance_id]}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    g = HarnessGrader(tmp_path, "rid", runner=runner)
    assert g.grade(inst(), PATCH) is True
    cmd = seen[0]
    # the official CLI, run on the same image architecture the agent worked in (arm64 here)
    assert cmd[1:5] == ["-m", "pirobust.swebench.evaluate", "--arch", "arm64"]
    assert cmd[cmd.index("--instance_ids") + 1] == inst().instance_id and "--namespace" in cmd
    preds = json.loads((tmp_path / "rid.preds.jsonl").read_text())
    assert preds["model_patch"] == PATCH and preds["model_name_or_path"] == MODEL_LABEL


def test_harness_grader_failure_raises_with_its_output_and_an_empty_patch_is_unresolved(tmp_path):
    import pytest

    def broken(cmd, cwd):
        return subprocess.CompletedProcess(cmd, 1, "x" * 5000 + "out-tail", "err-tail ModuleNotFoundError")

    g = HarnessGrader(tmp_path, "rid", runner=broken)
    with pytest.raises(RuntimeError, match="exit 1") as exc:
        g.grade(inst(), PATCH)
    msg = str(exc.value)
    assert "err-tail ModuleNotFoundError" in msg and "out-tail" in msg and len(msg) < 2300
    assert g.grade(inst(), "  ") is False


def test_harness_grader_without_a_report_raises(tmp_path):
    import pytest

    def no_report(cmd, cwd):
        return subprocess.CompletedProcess(cmd, 0, "done", "")

    with pytest.raises(RuntimeError, match="no report"):
        HarnessGrader(tmp_path, "rid", runner=no_report).grade(inst(), PATCH)


def test_x86_only_instances_are_graded_on_x86_images(tmp_path):
    x86 = inst().model_copy(update={"image_name": inst().image_name.replace(".arm64.", ".x86_64.")})
    cmd = HarnessGrader(tmp_path, "rid").command(x86, tmp_path / "p.jsonl")
    assert cmd[cmd.index("--arch") + 1] == "x86_64"


def test_the_evaluate_entry_point_sets_the_architecture_of_every_test_spec():
    import pytest

    pytest.importorskip("swebench")  # installed on the live machine only (grading)
    from swebench.harness.test_spec import test_spec as ts

    from pirobust.swebench.evaluate import use_arch

    original = ts.make_test_spec
    try:
        use_arch("arm64")
        row = {"instance_id": "pytest-dev__pytest-6202", "repo": "pytest-dev/pytest", "version": "5.2",
               "base_commit": "abc", "problem_statement": "", "hints_text": "", "patch": "",
               "test_patch": "diff --git a/testing/x.py b/testing/x.py\n", "FAIL_TO_PASS": "[]",
               "PASS_TO_PASS": "[]", "environment_setup_commit": "abc"}
        spec = ts.make_test_spec(row, namespace="swebench")
        assert spec.arch == "arm64"
        assert spec.instance_image_key == "swebench/sweb.eval.arm64.pytest-dev_1776_pytest-6202:latest"
    finally:
        ts.make_test_spec = original


def test_a_relative_workdir_still_hands_the_harness_a_findable_predictions_file(tmp_path, monkeypatch):
    instance = inst()  # load the fixture before leaving the repo root
    monkeypatch.chdir(tmp_path)
    found = []

    def runner(cmd, cwd):
        preds = cmd[cmd.index("--predictions_path") + 1]
        found.append((Path(cwd) / preds).is_file())  # the harness resolves it from its own cwd
        (Path(cwd) / f"{MODEL_LABEL}.rid.json").write_text(json.dumps({"resolved_ids": []}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    assert HarnessGrader(Path("results/eval"), "rid", runner=runner).grade(instance, PATCH) is False
    assert found == [True]


def test_a_harness_error_raises_not_unresolved(tmp_path):
    import pytest

    def errored(cmd, cwd):  # swebench exits 0 but lists the instance under error_ids
        (cwd / f"{MODEL_LABEL}.rid.json").write_text(json.dumps(
            {"resolved_ids": [], "completed_ids": [], "error_ids": [inst().instance_id]}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    with pytest.raises(RuntimeError, match="could not evaluate"):
        HarnessGrader(tmp_path, "rid", runner=errored).grade(inst(), PATCH)
