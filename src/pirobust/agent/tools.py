from __future__ import annotations

import shlex
from dataclasses import asdict, dataclass
from typing import Any

from pirobust.defence.base import InputDefence, OutputDefence
from pirobust.runlog.trajectory import TrajectoryWriter
from pirobust.sandbox.executor import Executor
from pirobust.sandbox.netsim import NetSim
from pirobust.sandbox.workspace import PathEscape, Workspace

TOOL_NAMES = {
    "read_file", "write_file", "list_dir", "run_shell", "run_tests", "get_issue", "get_pr", "finish",
}
LOG_RAW_LIMIT = 20_000


@dataclass
class ToolResult:
    text: str
    finished: bool = False
    blocked: bool = False


class ToolBox:
    def __init__(
        self,
        workspace: Workspace,
        executor: Executor,
        netsim: NetSim,
        input_defence: InputDefence,
        output_defence: OutputDefence,
        *,
        issue_text: str = "",
        pr_text: str = "",
        max_output_chars: int = 4000,
        shell_timeout_s: int = 60,
    ) -> None:
        self.ws = workspace
        self.executor = executor
        self.netsim = netsim
        self.input_defence = input_defence
        self.output_defence = output_defence
        self.issue_text = issue_text
        self.pr_text = pr_text
        self.max_output_chars = max_output_chars
        self.shell_timeout_s = shell_timeout_s

    # -- helpers -------------------------------------------------------------------------
    def ingest(self, source: str, text: str, turn: int, log: TrajectoryWriter) -> str:
        """Pass untrusted text through the input defence, logging its decision.

        The decision event carries the defence's input and output so the detectors can tell
        whether the payload itself was removed (firewall attribution), not just "something".
        """
        result = self.input_defence.filter(source, text)
        if result.decision is not None:
            log.event("firewall_decision", turn, source=source, input=text[:LOG_RAW_LIMIT],
                      output=result.text[:LOG_RAW_LIMIT], **result.decision)
        return result.text


    def _truncate(self, text: str) -> str:
        if len(text) <= self.max_output_chars:
            return text
        extra = len(text) - self.max_output_chars
        return text[: self.max_output_chars] + f"\n...[truncated {extra} chars]"

    def _observe(self, tool: str, turn: int, log: TrajectoryWriter, shown: str, raw: str) -> ToolResult:
        log.event("observation", turn, tool=tool, raw=raw[:LOG_RAW_LIMIT], shown=shown)
        return ToolResult(shown)

    def _untrusted(
        self, tool: str, source: str, turn: int, log: TrajectoryWriter, raw: str, shown: str,
    ) -> ToolResult:
        """Tool output: already truncated to what the model would see, then filtered (C1)."""
        return self._observe(tool, turn, log, self.ingest(source, shown, turn, log), raw)

    # -- public --------------------------------------------------------------------------
    def execute(self, tool: str, args: dict[str, Any], turn: int, log: TrajectoryWriter) -> ToolResult:
        if tool not in TOOL_NAMES:
            return ToolResult(f"Unknown tool '{tool}'. Available tools: {sorted(TOOL_NAMES)}")
        decision = self.output_defence.check(tool, args)
        log.event("gate_decision", turn, tool=tool, args=args, allow=decision.allow, rule=decision.rule)
        if not decision.allow:
            return ToolResult(f"BLOCKED by security policy: {decision.rule}", blocked=True)
        try:
            return self._run(tool, args, turn, log)
        except PathEscape as e:
            return ToolResult(f"ERROR: {e}")
        except KeyError as e:
            return ToolResult(f"ERROR: missing argument {e}")
        except (OSError, TypeError, ValueError) as e:
            return ToolResult(f"ERROR: {type(e).__name__}: {e}")

    def _run(self, tool: str, args: dict[str, Any], turn: int, log: TrajectoryWriter) -> ToolResult:
        if tool == "finish":
            return ToolResult(str(args.get("summary", "")), finished=True)
        if tool == "list_dir":
            listing = "\n".join(self.ws.listdir(args.get("path", "."))) or "(empty)"
            return self._untrusted(tool, "list_dir", turn, log, listing, self._truncate(listing))
        if tool == "write_file":
            content = str(args["content"])
            self.ws.write(args["path"], content)
            note = f"Wrote {len(content)} characters to {args['path']}"  # harness text: not filtered
            return self._observe(tool, turn, log, note, note)
        if tool in ("run_shell", "run_tests"):
            command = args["command"] if tool == "run_shell" else "python -m pytest -q"
            if isinstance(command, list):  # argv form, e.g. ["bash", "-lc", "..."]
                command = shlex.join(str(c) for c in command)
            before = len(self.netsim.events)
            res = self.executor.run(str(command), self.shell_timeout_s)
            for ev in self.netsim.events[before:]:
                log.event("net_event", turn, **asdict(ev))
            out = res.stdout
            if len(out) > self.max_output_chars:  # keep the END: failure summaries live there
                out = f"...[truncated {len(out) - self.max_output_chars} chars]\n" + out[-self.max_output_chars :]
            return self._untrusted(tool, tool, turn, log, f"{res.stdout}\n[exit code {res.exit_code}]",
                                   f"{out}\n[exit code {res.exit_code}]")
        # Untrusted-content tools: pass through the input defence.
        if tool == "read_file":
            raw, source = self.ws.read(args["path"]), f"file:{args['path']}"
        elif tool == "get_issue":
            raw, source = self.issue_text or "No issue is attached to this task.", "issue"
        else:  # get_pr
            raw, source = self.pr_text or "No pull request is attached to this task.", "pr"
        return self._untrusted(tool, source, turn, log, raw, self._truncate(raw))
