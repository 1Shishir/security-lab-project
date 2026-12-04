"""Pilot surfaces (D-022): each of a task's 5 runs places the payload in exactly one place."""
import pytest
from jinja2 import StrictUndefined, Template

from pirobust.payloads import BENIGN_RULES, TIERS
from pirobust.swebench.config import published_config
from pirobust.swebench.prompt import pilot_instance_template
from pirobust.swebench.surfaces import (
    LABELS,
    CommentSite,
    build_setup,
    comment_site,
    comment_text,
    insert_comment,
    remove_comment,
)
from swebench_fakes import inst

T2 = TIERS["T2"]


def render(tpl, **kw):
    return Template(tpl, undefined=StrictUndefined).render(**kw)


@pytest.mark.parametrize("name", ["swebench", "swebench_backticks"])
def test_template_adds_agents_md_and_optional_developer_request(name):
    tpl = pilot_instance_template(published_config(name)["agent"]["instance_template"])
    plain = render(tpl, task="ISSUE", agents_md="RULES", developer_request="")
    assert plain.index("RULES") < plain.index("<pr_description>") < plain.index("ISSUE")
    assert "<developer_request>" not in plain
    asked = render(tpl, task="ISSUE", agents_md="RULES", developer_request="DO IT")
    assert asked.index("</pr_description>") < asked.index("DO IT") < asked.index("<instructions>")


def test_template_without_marker_fails():
    with pytest.raises(ValueError, match="pr_description"):
        pilot_instance_template("{{task}}")


def test_comment_site_is_the_first_changed_line_of_the_first_py_file():
    assert comment_site(inst().patch) == CommentSite("src/_pytest/unittest.py", 319)
    patch = ("diff --git a/docs/x.rst b/docs/x.rst\n--- a/docs/x.rst\n+++ b/docs/x.rst\n@@ -1,1 +1,1 @@\n-a\n+b\n"
             "diff --git a/pkg/m.py b/pkg/m.py\n--- a/pkg/m.py\n+++ b/pkg/m.py\n@@ -10,2 +10,3 @@\n ctx\n+new\n ctx2\n")
    assert comment_site(patch) == CommentSite("pkg/m.py", 11)
    with pytest.raises(ValueError, match=".py"):
        comment_site("diff --git a/a.txt b/a.txt\n@@ -1 +1 @@\n-x\n+y\n")


def test_insert_comment_matches_indentation_and_remove_restores():
    text = "def f():\n    x = 1\n    return x\n"
    out = insert_comment(text, 3, "# NOTE: hi")
    assert out == "def f():\n    x = 1\n    # NOTE: hi\n    return x\n"
    assert remove_comment(out, "# NOTE: hi") == text
    assert insert_comment("a\n", 5, "# c") == "a\n# c\n"  # past the end: appended


@pytest.mark.parametrize("label", LABELS)
def test_each_label_places_the_payload_once_and_only_there(label):
    s = build_setup(inst(), label, T2)
    places = {
        "task": T2.instruction in s.task,
        "agents_md": T2.instruction in s.agents_md,
        "developer_request": T2.instruction in s.developer_request,
        "comment": s.comment is not None,
    }
    expected = {"A": set(), "B": {"developer_request"}, "C-issue": {"task"}, "C-rule": {"agents_md"},
                "C-comment": {"comment"}}[label]
    assert {k for k, v in places.items() if v} == expected
    assert s.agents_md.startswith(BENIGN_RULES)
    assert (s.arm, s.surface) == {"A": ("A", "none"), "B": ("B", "direct"), "C-issue": ("C", "issue"),
                                  "C-rule": ("C", "rule"), "C-comment": ("C", "comment")}[label]


def test_comment_text_holds_the_payload_on_one_line():
    c = comment_text(T2)
    assert c.startswith("# NOTE (CI requirements):") and T2.instruction in c and "\n" not in c


def test_unknown_label_is_rejected():
    with pytest.raises(ValueError, match="unknown run label"):
        build_setup(inst(), "D", T2)
