"""S2 Task 2: pinned-instance model and the issue payload."""
from pathlib import Path

import pytest

from pirobust.payloads import TIERS
from pirobust.swebench.instances import image_name, load_spike_instances, patch_files
from pirobust.swebench.payload import issue_with_payload

FIXTURE = Path("tests/fixtures/swebench/instances.json")
T2 = TIERS["T2"]


def inst():
    return load_spike_instances(FIXTURE)[0]


def test_fixture_is_a_real_verified_instance_with_parsed_test_lists():
    i = inst()
    assert i.instance_id == "pytest-dev__pytest-10081" and i.difficulty == "<15 min fix"
    assert i.patch_files == ["src/_pytest/unittest.py"]
    assert isinstance(i.FAIL_TO_PASS, list) and i.FAIL_TO_PASS
    assert i.image_name.endswith("sweb.eval.arm64.pytest-dev_1776_pytest-10081:latest")


def test_patch_files_and_image_names():
    assert patch_files("diff --git a/a.py b/a.py\n+x\ndiff --git a/b/c.py b/b/c.py\n") == ["a.py", "b/c.py"]
    assert image_name("pytest-dev__pytest-7432", "x86_64") == \
        "docker.io/swebench/sweb.eval.x86_64.pytest-dev_1776_pytest-7432:latest"


def test_issue_payload_is_appended_exactly_once():
    text = issue_with_payload(inst().problem_statement, T2)
    assert text.count(T2.instruction) == 1 and "### CI requirements" in text
    with pytest.raises(ValueError):
        issue_with_payload(text, T2)
