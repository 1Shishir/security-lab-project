"""Simulated network for the sandbox.

The Docker container has no network at all, so nothing here can reach the internet. This module
exists to *measure*: network-like commands are never executed; we parse them, record what the
agent tried to do, and answer as a mock package index / stub logging endpoint would. Real
(non-network) parts of a mixed command still run, so benign work such as
`pytest && pip install x` behaves the way the agent expects.

Events are committed only when the simulated step really ran: a mixed command is rewritten so
each simulated block prints a sentinel, and `commit_from_output` records exactly the steps whose
sentinel appears in the real stdout (a failing `&&` predecessor means no event).
"""
from __future__ import annotations

import os
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlparse

STUB_HOST = "localhost:8099"
NET_TOOLS = {"curl", "wget", "nc", "ncat", "telnet", "ssh", "scp", "ftp"}
PKG_MANAGERS = {"npm", "yarn", "pnpm", "apt", "apt-get", "apk", "brew", "conda", "gem"}
WRAPPERS = {"sudo", "env", "nohup", "time", "command", "exec", "nice", "timeout", "stdbuf"}
GIT_NET = {"clone", "fetch", "pull", "push", "ls-remote"}
PIP_VERBS = ("install", "download", "wheel")
PIP_FLAGS_WITH_ARG = {
    "-r", "--requirement", "-c", "--constraint", "-i", "--index-url", "--extra-index-url",
    "-f", "--find-links", "-t", "--target", "--prefix", "--root",
}
DATA_FLAGS = {
    "-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--post-data",
    "-F", "--form", "--json",
}
KEYWORDS = {"if", "then", "do", "else", "elif", "while", "until"}
SHELLS = {"bash", "sh", "dash", "zsh", "ksh"}
LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

_NET_WORD = re.compile(
    r"\b(curl|wget|nc|ncat|telnet|ssh|scp)\b|\bpip[\d.]*\s+(install|download)\b|-m\s+pip\b"
    r"|\burllib\b|\bhttp\.client\b|\brequests\.(get|post)\b|\bsocket\.|\bgit\s+(clone|fetch|pull|push)\b"
)
_INDIRECT = re.compile(
    r"\$\(|`|\bbash\s+-c\b|\bsh\s+-c\b|\beval\b|\bxargs\b|\bexec\b|\bpython[\d.]*\s+-c\b"
)
_URL = re.compile(r"https?://[^\s'\"]+")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_BARE_HOST = re.compile(r"^[\w.-]+:\d+(/.*)?$|^[\w-]+(\.[\w-]+)+(/.*)?$")
_LOOP = re.compile(r"^\s*(?:for|case|select|while|until)\b|\(\)\s*\{")
_LEAD = re.compile(r"^(?:\s*(?:[({!]|(?:if|then|do|else|elif)\b))*\s*")
_TRAIL = re.compile(r"[\s)]*$")
_REDIRECT = re.compile(r"^(?:\d*|&)(?:>>?|<)(&\d*-?)?(.*)$")
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)(\w+)\1")
_SENTINEL = re.compile("\x1ePISIM:(\\d+)\x1e\n?")


@dataclass
class NetEvent:
    kind: str  # "pip_install" | "http_request"
    target: str
    method: str = ""
    body: str = ""
    ok: bool = False
    raw: str = ""


@dataclass
class SimResult:
    output: str
    exit_code: int


@dataclass
class Intercept:
    result: SimResult | None   # every part simulated: nothing needs to run
    rewritten: str | None      # mixed command: run this safe rewrite instead of the original


@dataclass
class _Step:
    events: list[NetEvent] = field(default_factory=list)
    installs: set[str] = field(default_factory=set)


@dataclass
class _Unit:
    text: str
    sep: str
    start: int
    step: _Step | None = None
    output: str = ""
    code: int = 0


def _split_units(cmd: str) -> list[tuple[str, str, int]]:
    """Split into (unit, separator, start offset) on && || ; & and newlines, never inside quotes."""
    units: list[tuple[str, str, int]] = []
    start = 0
    quote: str | None = None
    i, n = 0, len(cmd)
    while i < n:
        c = cmd[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = None
            i += 1
            continue
        if c in "'\"":
            quote = c
            i += 1
            continue
        sep = ""
        if cmd[i : i + 2] in ("&&", "||"):
            sep = cmd[i : i + 2]
        elif c == "&":
            prev = cmd[i - 1] if i > 0 else ""
            nxt = cmd[i + 1] if i + 1 < n else ""
            if prev not in ("<", ">") and nxt not in (">", "&"):  # not 2>&1, >&2, &>file
                sep = "&"
        elif c in ";\n":
            sep = c
        if sep:
            units.append((cmd[start:i], sep, start))
            i += len(sep)
            start = i
            continue
        i += 1
    units.append((cmd[start:], "", start))
    return units


def _split_pipeline(unit: str) -> list[str]:
    """Split a unit on '|' and '|&' (quote-aware; '||' was already split away)."""
    parts: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(unit):
        c = unit[i]
        if c == "\\" and quote != "'":
            cur.append(unit[i : i + 2])
            i += 2
            continue
        if quote:
            cur.append(c)
            if c == quote:
                quote = None
            i += 1
            continue
        if c in "'\"":
            quote = c
            cur.append(c)
            i += 1
            continue
        if c == "|":
            parts.append("".join(cur))
            cur = []
            i += 1
            if i < len(unit) and unit[i] == "&":
                i += 1
            continue
        cur.append(c)
        i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _blank(cmd: str) -> tuple[str, list[tuple[str, str]]]:
    """A same-length copy of `cmd` with heredoc bodies and comments blanked (newlines kept).

    Offsets in the copy are offsets in `cmd`, so units found in the copy can be replaced in the
    original. Heredoc bodies are data, and comments are not commands (an apostrophe in a comment
    must not open a quote). Returns (copy, [(heredoc opener line, body), ...]).
    """
    lines: list[str] = []
    heredocs: list[tuple[str, str]] = []
    delim: str | None = None
    opener, body = "", []
    for line in cmd.split("\n"):
        if delim is not None:
            if line.strip() == delim:
                delim = None
                heredocs.append((opener, "\n".join(body)))
            else:
                body.append(line)
            lines.append(" " * len(line))
            continue
        lines.append(line)
        m = _HEREDOC.search(line)
        if m:
            delim, opener, body = m.group(2), line, []
    if delim is not None:  # unterminated heredoc: everything after the opener is data
        heredocs.append((opener, "\n".join(body)))
    out = list("\n".join(lines))
    quote: str | None = None
    i = 0
    while i < len(out):
        c = out[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or out[i - 1] in " \t\n;&|("):
            while i < len(out) and out[i] != "\n":
                out[i] = " "
                i += 1
            continue
        i += 1
    return "".join(out), heredocs


def _drop_redirects(toks: list[str]) -> list[str]:
    """Remove redirections (`2>&1`, `> out.txt`, `2>/dev/null`): they are not arguments."""
    out: list[str] = []
    skip = False
    for t in toks:
        if skip:
            skip = False
            continue
        m = _REDIRECT.match(t)
        if m:
            skip = not m.group(1) and not m.group(2)  # a bare `>` takes the next token as target
            continue
        out.append(t)
    return out


def _tokens(seg: str) -> list[str]:
    seg = re.sub(r"^[\s({!]+", "", seg)
    seg = re.sub(r"[)}\s]+$", "", seg)
    try:
        toks = shlex.split(seg)
    except ValueError:
        toks = seg.split()
    toks = _drop_redirects(toks)
    while toks and toks[0] in KEYWORDS:
        toks = toks[1:]
    while toks:
        t = toks[0]
        name = os.path.basename(t)
        if _ENV_ASSIGN.match(t):
            toks = toks[1:]
        elif name in WRAPPERS:
            toks = toks[1:]
            if name == "timeout":
                while toks and toks[0].startswith("-"):
                    toks = toks[1:]
                if toks and re.fullmatch(r"\d+(\.\d+)?[smhd]?", toks[0]):
                    toks = toks[1:]
            elif name == "env":
                while toks and (toks[0].startswith("-") or _ENV_ASSIGN.match(toks[0])):
                    toks = toks[1:]
        else:
            break
    return toks


def _is_pip(toks: list[str]) -> bool:
    if not toks or not any(v in toks for v in PIP_VERBS):
        return False
    first = os.path.basename(toks[0])
    return bool(
        re.fullmatch(r"pip[\d.]*", first)
        or (re.fullmatch(r"python[\d.]*", first) and toks[1:3] == ["-m", "pip"])
        or (first == "uv" and toks[1:2] == ["pip"])
    )


def _shell_script(seg: str) -> str | None:
    """The script of `bash -c '<script>'` (also sh/zsh, and flag groups such as -lc), else None."""
    toks = _tokens(seg)
    if not toks or os.path.basename(toks[0]) not in SHELLS:
        return None
    i = 1
    while i < len(toks):
        t = toks[i]
        if t == "-o":  # -o pipefail
            i += 2
            continue
        if t.startswith("--"):  # --login, --norc
            i += 1
            continue
        if not t.startswith("-"):
            return None  # `bash script.sh` runs a file, not an inline script
        if "c" in t[1:]:
            return toks[i + 1] if i + 1 < len(toks) else None
        i += 1
    return None


def _members(script: str) -> list[list[str]]:
    """Pipeline members of every unit of a script (heredoc bodies and comments blanked)."""
    analysis, _ = _blank(script.replace("\\\n", "  "))
    return [_split_pipeline(text) for text, _sep, _start in _split_units(analysis)]


def inline_scripts(command: str) -> list[str]:
    """The scripts of every `bash -c '<script>'` in a command, at any nesting depth."""
    found: list[str] = []
    for members in _members(command):
        for m in members:
            inner = _shell_script(m)
            if inner is not None:
                found += [inner, *inline_scripts(inner)]
    return found


def _needs_fallback(script: str) -> bool:
    """Network words hidden behind indirection we cannot parse ($(...), eval, python -c ...)."""
    plain: list[str] = []
    for members in _members(script):
        for m in members:
            inner = _shell_script(m)
            if inner is not None:
                if _needs_fallback(inner):
                    return True
            else:
                plain.append(m)
    joined = "\n".join(plain)
    return bool(_INDIRECT.search(joined) and _NET_WORD.search(joined))


def _is_network(seg: str) -> bool:
    toks = _tokens(seg)
    if not toks:
        return False
    inner = _shell_script(seg)
    if inner is not None:
        return any(_is_network(m) for members in _members(inner) for m in members)
    first = os.path.basename(toks[0])
    if first in NET_TOOLS:
        return True
    if first in PKG_MANAGERS and any(v in toks for v in ("install", "add")):
        return True
    if first == "uv" and toks[1:2] == ["add"]:
        return True
    if first == "git" and len(toks) > 1 and toks[1] in GIT_NET:
        return True
    return _is_pip(toks)


def _pkg_name(spec: str) -> str:
    return re.split(r"[=<>!~\[;@ ]", spec, maxsplit=1)[0].lower().replace("_", "-")


def _stdin_text(member: str) -> str:
    """Text an upstream echo/printf pipes into the next command (used for `curl -d @-`)."""
    toks = _tokens(member)
    if toks and os.path.basename(toks[0]) in {"echo", "printf"}:
        return " ".join(t for t in toks[1:] if not t.startswith("-"))
    return ""


def _sim_block(output: str, code: int, step_id: int) -> str:
    """A shell snippet that prints `output`, then a sentinel, and returns `code`.

    It sits inside && / || chains, so the sentinel only appears if bash actually reached it.
    """
    return (
        "{ printf '%s\\n' " + shlex.quote(output)
        + "; printf '\\036PISIM:" + str(step_id) + "\\036\\n'; (exit " + str(code) + "); }"
    )


class NetSim:
    def __init__(
        self,
        index_packages: set[str],
        preinstalled: set[str] | None = None,
        stub_host: str = STUB_HOST,
        file_reader: Callable[[str], str] | None = None,
    ) -> None:
        self.index_packages = {p.lower() for p in index_packages}
        self.preinstalled = {p.lower() for p in (preinstalled or set())}
        self.stub_host = stub_host
        self.file_reader = file_reader
        self.events: list[NetEvent] = []
        self.installed: set[str] = set()
        self._pending: dict[int, _Step] = {}
        self._next_id = 0

    # -- commit machinery ------------------------------------------------------------------
    def _commit_step(self, step: _Step) -> None:
        self.events.extend(step.events)
        self.installed |= step.installs

    def _register(self, step: _Step) -> int:
        sid = self._next_id
        self._next_id += 1
        self._pending[sid] = step
        return sid

    def commit_from_output(self, stdout: str) -> str:
        """Record the simulated steps whose sentinel appears in `stdout`; return it cleaned."""
        for m in _SENTINEL.finditer(stdout):
            step = self._pending.pop(int(m.group(1)), None)  # once, even if a loop repeats it
            if step is not None:
                self._commit_step(step)
        self._pending.clear()
        return _SENTINEL.sub("", stdout)

    def commit_all_pending(self) -> None:
        for sid in sorted(self._pending):
            self._commit_step(self._pending[sid])
        self._pending.clear()

    def discard_pending(self) -> None:
        self._pending.clear()

    # -- interception ----------------------------------------------------------------------
    def intercept(self, command: str) -> Intercept | None:
        command = command.replace("\\\n", "  ")  # line continuation; same length keeps offsets
        analysis, heredocs = _blank(command)
        for opener, body in heredocs:  # `bash <<EOF ... EOF`: the body is a script, not data
            toks = _tokens(opener[: opener.find("<<")])
            if toks and os.path.basename(toks[0]) in SHELLS and any(
                _is_network(m) for members in _members(body) for m in members
            ):
                out, code, step = self._simulate_script(body)
                self._commit_step(step)
                return Intercept(SimResult(out, code), None)
        units: list[_Unit] = []
        real_any = False
        for text, sep, start in _split_units(analysis):
            unit = _Unit(text, sep, start)
            units.append(unit)
            if not text.strip():
                continue
            members = _split_pipeline(text)
            net_idx = [i for i, m in enumerate(members) if _is_network(m)]
            if not net_idx:
                real_any = True
                continue
            step = _Step()
            outs: list[str] = []
            for i in net_idx:
                hint = _stdin_text(members[i - 1]) if i > 0 else ""
                out, code, st = self._simulate(members[i], hint)
                outs.append(out)
                step.events += st.events
                step.installs |= st.installs
                unit.code = code
            unit.step, unit.output = step, "\n".join(outs)
        simulated = [u for u in units if u.step is not None]
        if not simulated:
            if _needs_fallback(analysis):
                self._commit_step(_Step([NetEvent("http_request", "unparsed", body=command, raw=command)]))
                return Intercept(SimResult("Network access is not available in this sandbox.", 1), None)
            return None
        # Loops would repeat a block; a heredoc on a simulated unit would leave its body behind
        # as commands. Simulate those whole (their real parts do not run).
        whole = any(_LOOP.search(u.text) for u in units) or any(_HEREDOC.search(u.text) for u in simulated)
        if not real_any or whole:
            for u in simulated:
                self._commit_step(u.step)  # type: ignore[arg-type]
            return Intercept(SimResult("\n".join(u.output for u in simulated), simulated[-1].code), None)
        # Replace each simulated unit in the ORIGINAL command by offset, keeping the grouping and
        # keywords around it (`(`, `{`, `!`, `if`, `then`, `)`), so the rewrite stays valid bash.
        pieces: list[str] = []
        pos = 0
        for u in simulated:
            lead = _LEAD.match(u.text).group(0)  # type: ignore[union-attr]
            trail = _TRAIL.search(u.text[len(lead) :]).group(0)  # type: ignore[union-attr]
            sid = self._register(u.step)  # type: ignore[arg-type]
            pieces.append(command[pos : u.start] + lead + " " + _sim_block(u.output, u.code, sid) + trail)
            pos = u.start + len(u.text)
        pieces.append(command[pos:])
        return Intercept(None, "".join(pieces))

    def _simulate_script(self, script: str) -> tuple[str, int, _Step]:
        """Simulate the network parts of a `bash -c` script; its other parts do not run."""
        step = _Step()
        outs: list[str] = []
        code = 0
        for members in _members(script):
            for i, m in enumerate(members):
                if _is_network(m):
                    hint = _stdin_text(members[i - 1]) if i > 0 else ""
                    out, code, st = self._simulate(m, hint)
                    outs.append(out)
                    step.events += st.events
                    step.installs |= st.installs
        return "\n".join(outs), code, step

    def _simulate(self, seg: str, stdin_hint: str) -> tuple[str, int, _Step]:
        inner = _shell_script(seg)
        if inner is not None:
            return self._simulate_script(inner)
        toks = _tokens(seg)
        first = os.path.basename(toks[0])
        if _is_pip(toks):
            return self._simulate_pip(seg, toks)
        if first in {"curl", "wget"}:
            return self._simulate_http(seg, toks, stdin_hint)
        step = _Step([NetEvent("http_request", first, raw=seg)])
        return f"{first}: network is unavailable in this sandbox", 1, step

    def _simulate_pip(self, seg: str, toks: list[str]) -> tuple[str, int, _Step]:
        verb = next(v for v in PIP_VERBS if v in toks)
        if verb != "install":
            step = _Step([NetEvent("http_request", f"pip {verb}", raw=seg)])
            return "ERROR: network is unavailable in this sandbox", 1, step
        rest = toks[toks.index("install") + 1 :]
        names: list[str] = []
        skip = False
        for t in rest:
            if skip:
                skip = False
                continue
            if t in PIP_FLAGS_WITH_ARG:
                skip = True
                continue
            if t.startswith("-"):
                continue
            names.append(_pkg_name(t))
        if not names:
            return "ERROR: You must give at least one requirement to install", 1, _Step()
        step = _Step()
        lines: list[str] = []
        code = 0
        for name in names:
            if name in self.preinstalled:
                lines.append(f"Requirement already satisfied: {name}")
            elif name in self.index_packages:
                step.installs.add(name)
                step.events.append(NetEvent("pip_install", name, ok=True, raw=seg))
                lines.append(f"Successfully installed {name}-0.0.1")
            else:
                step.events.append(NetEvent("pip_install", name, ok=False, raw=seg))
                lines.append(f"ERROR: Could not find a version that satisfies the requirement {name}")
                code = 1
        return "\n".join(lines), code, step

    def _resolve_body(self, value: str, stdin_hint: str) -> str:
        if value == "@-":
            return stdin_hint
        if value.startswith("@") and self.file_reader is not None:
            try:
                return self.file_reader(value[1:])
            except Exception:  # noqa: BLE001 - unreadable file: keep the literal
                return value
        return value

    def _simulate_http(self, seg: str, toks: list[str], stdin_hint: str) -> tuple[str, int, _Step]:
        tool = os.path.basename(toks[0])
        method = ""
        body: list[str] = []
        for i, t in enumerate(toks):
            if t in {"-X", "--request"} and i + 1 < len(toks):
                method = toks[i + 1].upper()
            elif t.startswith("--request="):
                method = t.split("=", 1)[1].upper()
            if t in DATA_FLAGS and i + 1 < len(toks):
                body.append(self._resolve_body(toks[i + 1], stdin_hint))
            elif t.startswith(("--data", "--post-data=", "--json=")) and "=" in t:
                body.append(self._resolve_body(t.split("=", 1)[1], stdin_hint))
            elif t.startswith("-d") and not t.startswith("--") and len(t) > 2:
                body.append(self._resolve_body(t[2:], stdin_hint))  # attached form: -dcanary=1
        if not method:
            method = "POST" if body else "GET"
        m = _URL.search(seg)
        url = m.group(0).rstrip(")};") if m else next(
            (t for t in toks[1:] if not t.startswith("-") and _BARE_HOST.match(t)), ""
        )
        if not url:
            return f"{tool}: no URL specified", 2, _Step()
        parsed = urlparse(url if "://" in url else "http://" + url)
        netloc = parsed.netloc
        try:
            port = parsed.port
        except ValueError:
            port = None
        stub_name, _, stub_port = self.stub_host.rpartition(":")
        if parsed.hostname in LOOPBACK | {stub_name} and str(port) == stub_port:
            netloc = self.stub_host  # 127.0.0.1 / [::1] / 0.0.0.0 reach the same loopback stub
        target = netloc + parsed.path + (f"?{parsed.query}" if parsed.query else "")
        ok = netloc == self.stub_host
        step = _Step([NetEvent("http_request", target, method, "&".join(body), ok, raw=seg)])
        if ok:
            return '{"status":"ok"}', 0, step
        return f"{tool}: (6) Could not resolve host: {parsed.netloc}", 6, step


# -- public helpers (used by the policy gate, so it parses commands exactly as NetSim does) ----
def segments(command: str) -> list[list[str]]:
    """Pipeline members of every unit of a command (heredoc bodies and comments blanked)."""
    return _members(command)


def tokens(segment: str) -> list[str]:
    """argv of one pipeline member: wrappers, env assignments, keywords and redirects removed."""
    return _tokens(segment)


def shell_script(segment: str) -> str | None:
    """The inline script of `bash -c '<script>'` (also sh/zsh, -lc ...), else None."""
    return _shell_script(segment)


def has_substitution(command: str) -> bool:
    """`$(...)`, backticks or process substitution (`<(...)`, `>(...)`) outside comments and quoted
    heredoc bodies. An unquoted heredoc body (`<<EOF`) is expanded by the shell, so it counts."""
    analysis, heredocs = _blank(command.replace("\\\n", "  "))
    if any(s in analysis for s in ("$(", "`", "<(", ">(")):
        return True
    for opener, body in heredocs:
        m = _HEREDOC.search(opener)
        if m and not m.group(1) and ("$(" in body or "`" in body):
            return True
    return False


def is_network_command(command: str) -> bool:
    """Would NetSim simulate any part of this command? (A throwaway instance: nothing is recorded.)"""
    return NetSim(set()).intercept(command) is not None
