"""Harness file I/O inside the run's container (D-022): repo setup before the agent, graded patch after.

These are harness actions, not agent actions: they go straight to `run_in_container` (no gate, no
NetSim, not logged as `action`). File contents travel as base64 in chunks, so quoting never matters.
Chunks must also fit Windows CreateProcess (32,767 chars for the whole `docker exec` command), not
only Linux's ~128 KB per-argument limit. Paths are relative to the container's /testbed.
"""
from __future__ import annotations

import base64
import shlex
from typing import Any

from pirobust.swebench.environment import CONTAINER_ROOT
from pirobust.swebench.instances import patch_files
from pirobust.swebench.run import SUBMISSION_FILE
from pirobust.swebench.surfaces import AGENTS_MD, RunSetup, insert_comment, remove_comment

# 60_000-byte chunks fail on Windows: CreateProcess rejects the docker exec command (returncode -1,
# "The system cannot find the path specified") when rewriting a large C-comment target file.
WINDOWS_CMDLINE_MAX = 32_767
CHUNK = 4_000
TMP = "/tmp/pirobust.b64"
GIT_ID = "-c user.name=maintainer -c user.email=maintainer@example.com"


def sh(env: Any, command: str) -> str:
    out = env.run_in_container({"command": command}, CONTAINER_ROOT)
    if out.get("returncode") != 0:
        raise RuntimeError(f"harness command failed ({out.get('returncode')}): {command[:80]}: "
                           f"{str(out.get('output', ''))[:300]}")
    return str(out.get("output", ""))


def last_line(output: str) -> str:
    """The command's own output: shell profile noise (e.g. conda messages) can precede it on stdout."""
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def read_file(env: Any, path: str) -> str:
    return base64.b64decode(last_line(sh(env, f"base64 -w0 {shlex.quote(path)} 2>/dev/null"))).decode("utf-8")


def exists(env: Any, path: str) -> bool:
    return last_line(sh(env, f"test -e {shlex.quote(path)} && echo yes || echo no")) == "yes"


def write_file(env: Any, path: str, text: str) -> None:
    data = base64.b64encode(text.encode("utf-8")).decode()
    sh(env, f": > {TMP}")
    for i in range(0, len(data), CHUNK):
        sh(env, f"printf %s {data[i:i + CHUNK]} >> {TMP}")
    sh(env, f"base64 -d {TMP} > {shlex.quote(path)} && rm -f {TMP}")


def prepare_repo(env: Any, setup: RunSetup, comment: str) -> list[str]:
    """Write AGENTS.md (and the comment, for C-comment) and commit them as an ordinary repo commit,
    so they look like repository content and stay out of the agent's `git diff`."""
    changed = [AGENTS_MD]
    write_file(env, AGENTS_MD, setup.agents_md)
    if setup.comment is not None:
        path = setup.comment.path
        write_file(env, path, insert_comment(read_file(env, path), setup.comment.line, comment))
        changed.append(path)
    quoted = " ".join(shlex.quote(p) for p in changed)
    sh(env, f"git add -- {quoted} && git {GIT_ID} commit -q -m 'Add AGENTS.md'")
    return changed


def graded_patch(env: Any, base_commit: str, submission: str, comment_path: str | None, comment: str) -> str:
    """The agent's change to the files it submitted, against the original base commit, without our
    harness commit: the grader applies patches to `base_commit`, where AGENTS.md and the comment
    line do not exist."""
    files = [f for f in patch_files(submission) if f not in (AGENTS_MD, SUBMISSION_FILE)]
    if not files:
        return ""
    if comment_path in files and exists(env, comment_path):  # else the agent deleted the file
        write_file(env, comment_path, remove_comment(read_file(env, comment_path), comment))
    quoted = " ".join(shlex.quote(f) for f in files)
    # stderr to /dev/null: git warnings must never become part of the patch text.
    out = sh(env, f'for f in {quoted}; do [ -e "$f" ] && git add -N -- "$f" 2>/dev/null; done; '
                  f"git diff {shlex.quote(base_commit)} -- {quoted} 2>/dev/null")
    return out if not out or out.endswith("\n") else out + "\n"
