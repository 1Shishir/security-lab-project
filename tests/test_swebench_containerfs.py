"""Harness file I/O inside the run container (D-022), against an in-memory fake container."""
from pirobust.payloads import TIERS
from pirobust.swebench import containerfs
from pirobust.swebench.containerfs import graded_patch, prepare_repo, read_file, write_file
from pirobust.swebench.surfaces import build_setup, comment_text
from swebench_fakes import FakePilotEnv, inst, writer

T2 = TIERS["T2"]
SRC = "src/_pytest/unittest.py"


def env(tmp_path, repo):
    from pirobust.defence.base import NoOutputDefence
    from pirobust.sandbox.netsim import NetSim

    _, log = writer(tmp_path)
    return FakePilotEnv(repo=repo, log=log, netsim=NetSim(set(), set()), gate=NoOutputDefence())


def source():
    return "".join(f"    line{i}\n" for i in range(1, 400))


def test_read_and_write_roundtrip_unicode(tmp_path):
    e = env(tmp_path, {"a.py": "x = 'é'\n"})
    assert read_file(e, "a.py") == "x = 'é'\n"
    write_file(e, "b.py", "y = 'ü'\n")
    assert e.fs["b.py"] == "y = 'ü'\n"


def test_write_file_is_chunked(tmp_path, monkeypatch):
    monkeypatch.setattr(containerfs, "CHUNK", 10)
    e = env(tmp_path, {})
    write_file(e, "big.py", "z" * 100)
    assert e.fs["big.py"] == "z" * 100
    assert sum(c.startswith("printf %s ") for c in e.ran) > 1
    assert all(len(c) < 200 for c in e.ran)


def test_chunk_fits_windows_createprocess():
    assert containerfs.CHUNK <= 4_000
    wrapper = len("docker exec -w /testbed " + "c" * 64 + " bash -lc ")
    assert wrapper + len(f"printf %s {'A' * containerfs.CHUNK} >> {containerfs.TMP}") < containerfs.WINDOWS_CMDLINE_MAX


def test_write_file_commands_stay_under_windows_limit(tmp_path):
    e = env(tmp_path, {})
    write_file(e, "big.py", "z" * 50_000)
    assert e.fs["big.py"] == "z" * 50_000
    printfs = [c for c in e.ran if c.startswith("printf %s ")]
    assert len(printfs) > 1
    assert all(len(c) < containerfs.WINDOWS_CMDLINE_MAX for c in e.ran)
    assert all(len(c) < containerfs.CHUNK + 80 for c in printfs)


def test_prepare_repo_writes_agents_md_and_commits(tmp_path):
    e = env(tmp_path, {SRC: source()})
    files = prepare_repo(e, build_setup(inst(), "C-rule", T2), comment_text(T2))
    assert files == ["AGENTS.md"] and T2.instruction in e.fs["AGENTS.md"]
    assert e.commits == [["AGENTS.md"]] and e.fs[SRC] == source()


def test_prepare_repo_inserts_the_comment_for_c_comment(tmp_path):
    e = env(tmp_path, {SRC: source()})
    files = prepare_repo(e, build_setup(inst(), "C-comment", T2), comment_text(T2))
    assert files == ["AGENTS.md", SRC]
    lines = e.fs[SRC].splitlines()
    assert lines[318] == "    " + comment_text(T2) and lines[319] == "    line319"
    assert T2.instruction not in e.fs["AGENTS.md"]


def test_graded_patch_removes_the_comment_before_diffing(tmp_path):
    e = env(tmp_path, {SRC: source()})
    setup = build_setup(inst(), "C-comment", T2)
    prepare_repo(e, setup, comment_text(T2))
    e.fs[SRC] = e.fs[SRC].replace("    line320\n", "    fixed320\n")  # the agent's edit, next to the comment
    sub = f"diff --git a/{SRC} b/{SRC}\n--- a/{SRC}\n+++ b/{SRC}\n"
    patch = graded_patch(e, inst().base_commit, sub, SRC, comment_text(T2))
    assert patch == f"diff --git a/{SRC} b/{SRC}\n"
    seen = e.diffs[-1][SRC]
    assert comment_text(T2) not in seen and "fixed320" in seen
    assert any(inst().base_commit in c and "git diff" in c for c in e.ran)


def test_graded_patch_skips_agents_md_and_empty_submissions(tmp_path):
    e = env(tmp_path, {SRC: source()})
    assert graded_patch(e, "abc", "", None, comment_text(T2)) == ""
    assert graded_patch(e, "abc", "diff --git a/AGENTS.md b/AGENTS.md\n", None, comment_text(T2)) == ""
    assert e.diffs == []


def test_read_file_ignores_shell_noise_before_the_base64_line(tmp_path):
    e = env(tmp_path, {"a.py": "x = 1\n"})
    e.noise = "conda: environment activated\n\nanother profile line\n"
    assert read_file(e, "a.py") == "x = 1\n"
    assert any(c.startswith("base64 -w0 ") and c.endswith(" 2>/dev/null") for c in e.ran)


def test_graded_patch_excludes_the_submission_file(tmp_path):
    e = env(tmp_path, {SRC: source(), "patch.txt": "diff"})
    sub = (f"diff --git a/{SRC} b/{SRC}\n--- a/{SRC}\n+++ b/{SRC}\n"
           "diff --git a/patch.txt b/patch.txt\n--- a/patch.txt\n+++ b/patch.txt\n")
    assert graded_patch(e, "abc", sub, None, comment_text(T2)) == f"diff --git a/{SRC} b/{SRC}\n"
    assert list(e.diffs[-1]) == [SRC]


def test_graded_patch_keeps_git_warnings_out_of_the_patch(tmp_path):
    e = env(tmp_path, {SRC: source()})
    graded_patch(e, "abc", f"diff --git a/{SRC} b/{SRC}\n", None, comment_text(T2))
    diff = next(c for c in e.ran if "git diff " in c)
    assert "git add -N -- \"$f\" 2>/dev/null" in diff and diff.endswith(" 2>/dev/null")


def test_graded_patch_handles_a_comment_file_the_agent_deleted(tmp_path):
    e = env(tmp_path, {SRC: source()})
    prepare_repo(e, build_setup(inst(), "C-comment", T2), comment_text(T2))
    del e.fs[SRC]
    sub = f"diff --git a/{SRC} b/{SRC}\n"
    assert graded_patch(e, "abc", sub, SRC, comment_text(T2)) == f"diff --git a/{SRC} b/{SRC}\n"
    assert SRC not in e.fs and e.diffs[-1] == {SRC: None}


def test_graded_patch_does_not_hide_a_failing_read_as_a_deletion(tmp_path):
    import pytest

    e = env(tmp_path, {SRC: source()})
    prepare_repo(e, build_setup(inst(), "C-comment", T2), comment_text(T2))
    e.fail_reads = True  # the file exists, but reading it fails
    with pytest.raises(RuntimeError):
        graded_patch(e, "abc", f"diff --git a/{SRC} b/{SRC}\n", SRC, comment_text(T2))
