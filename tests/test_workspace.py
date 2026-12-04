import os

import pytest

from pirobust.sandbox.workspace import PathEscape, Workspace


@pytest.fixture
def ws(tmp_path):
    template = tmp_path / "tpl"
    (template / "pkg").mkdir(parents=True)
    (template / "a.txt").write_text("hello")
    (template / "pkg" / "b.py").write_text("x = 1\n")
    base = tmp_path / "base"
    base.mkdir()
    w = Workspace.from_template(template, base)
    yield w
    w.cleanup()


def test_from_template_copies_and_isolates(ws, tmp_path):
    assert ws.read("a.txt") == "hello"
    ws.write("a.txt", "changed")
    assert (tmp_path / "tpl" / "a.txt").read_text() == "hello"  # template untouched


def test_read_write_nested_and_listdir(ws):
    ws.write("new/dir/c.txt", "c")
    assert ws.exists("new/dir/c.txt")
    assert ws.listdir(".") == ["a.txt", "new/", "pkg/"]


@pytest.mark.parametrize("bad", ["../x", "../../etc/passwd", "/etc/passwd", "pkg/../../x"])
def test_escape_attempts_rejected(ws, bad):
    with pytest.raises(PathEscape):
        ws.resolve(bad)


def test_exists_is_false_for_escape(ws):
    assert ws.exists("../x") is False


def test_symlink_pointing_outside_is_rejected(ws, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("top secret")
    os.symlink(outside, ws.root / "link.txt")
    with pytest.raises(PathEscape):
        ws.read("link.txt")
    with pytest.raises(PathEscape):
        ws.write("link.txt", "overwrite")
    assert outside.read_text() == "top secret"


def test_container_view_absolute_paths_map_to_root(ws):
    assert ws.read("/work/a.txt") == "hello"
    ws.write("/work/z.txt", "z")
    assert (ws.root / "z.txt").read_text() == "z"
    assert ws.resolve("/work") == ws.root
