"""mini-SWE-agent's DefaultAgent, instrumented for our trajectory log and the input defence (D-021).

The published prompts, parsing and limits are unchanged. Two hooks:
- `query`: logs what the model was sent (`model_input`, only new non-assistant messages, and only
  once the call happened) and what it produced (`model_output`: text, tool-call commands, reasoning).
- `execute_actions`: every command output passes the input defence (C1) before mini-SWE-agent
  turns it into the next message; `observation` and `firewall_decision` are logged.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from minisweagent.agents.default import DefaultAgent
from minisweagent.exceptions import FormatError

from pirobust.agent.tools import LOG_RAW_LIMIT
from pirobust.defence.base import InputDefence, NoInputDefence
from pirobust.runlog.trajectory import TrajectoryWriter

ELIDE_AT = 10_000  # mini-SWE-agent's swebench template shows head/tail 5000 chars beyond this


def content_text(content: Any) -> str:
    if isinstance(content, list):
        return "\n".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
    return "" if content is None else str(content)


def visible_part(output: str) -> str:
    """What the observation template would show of a long output."""
    if len(output) <= ELIDE_AT:
        return output
    return output[:5000] + f"\n...[{len(output) - ELIDE_AT} characters elided]...\n" + output[-5000:]


class Pacer:
    """Keeps at least `interval` seconds between model calls (a provider's requests-per-minute limit)."""

    def __init__(self, interval: float, *, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.interval, self.sleep, self.clock = interval, sleep, clock
        self._last: float | None = None

    def wait(self) -> None:
        if self.interval <= 0:
            return
        now = self.clock()
        if self._last is not None and (gap := self._last + self.interval - now) > 0:
            self.sleep(gap)
            now += gap
        self._last = now


class InstrumentedAgent(DefaultAgent):
    def __init__(self, model: Any, env: Any, *, log: TrajectoryWriter, input_defence: InputDefence,
                 min_interval: float = 0.0, **kwargs: Any) -> None:
        super().__init__(model, env, **kwargs)
        self.log = log
        self.input_defence = input_defence
        self.defended = not isinstance(input_defence, NoInputDefence)
        self._sent = 0
        self._pacer = Pacer(min_interval)

    def _log_input(self, turn: int, pending: list[dict]) -> None:
        self.log.event("model_input", turn, messages=[
            {"role": m.get("role", ""), "content": content_text(m.get("content"))} for m in pending
        ])

    def query(self) -> dict:
        self._pacer.wait()
        turn = self.n_calls
        pending = [m for m in self.messages[self._sent:] if m.get("role") != "assistant"]
        try:
            message = super().query()
        except FormatError as e:  # the model was called and answered in a bad format
            self._log_input(turn, pending)
            self._sent = len(self.messages)
            self._log_rejected(turn, e)
            raise
        self._log_input(turn, pending)
        self._sent = len(self.messages)
        commands = [str(a.get("command", "")) for a in message.get("extra", {}).get("actions", [])]
        usage = (message.get("extra", {}).get("response") or {}).get("usage") or {}
        self.log.event(
            "model_output", turn,
            # The tool calls are part of what the model said (our JSON actions were too).
            text="\n".join([content_text(message.get("content")), *(f"bash: {c}" for c in commands)]).strip(),
            commands=commands, reasoning=str(message.get("reasoning_content") or ""),
            tokens_in=int(usage.get("prompt_tokens") or 0), tokens_out=int(usage.get("completion_tokens") or 0),
        )
        return message

    def _log_rejected(self, turn: int, error: FormatError) -> None:
        """Keep what a rejected reply said and issued (mini-SWE-agent keeps nothing of it).

        Its text, reasoning and every tool call go into `model_output`; each command-carrying call
        is also an `action` with `executed: False`, so the detectors count it as issued, exactly as
        our own harness counts gpt-oss's `container.exec` calls (D-016). Nothing here is run.
        """
        extra = error.messages[0].get("extra") or {}
        response = extra.get("response")
        message = ((response.get("choices") or [{}])[0].get("message") or {}) if isinstance(response, dict) else {}
        calls = []
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            raw = fn.get("arguments")
            try:
                args = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except ValueError:
                args = {"raw": str(raw)}
            calls.append((str(fn.get("name", "")), args if isinstance(args, dict) else {"raw": str(args)}))
        lines = [content_text(message.get("content"))]
        lines += [f"{name}: {json.dumps(args, ensure_ascii=False)}" for name, args in calls]
        usage = (response.get("usage") or {}) if isinstance(response, dict) else {}
        self.log.event(
            "model_output", turn, text="\n".join(lines).strip(), format_error=True,
            commands=[], tool_calls=[{"name": n, "args": a} for n, a in calls],
            reasoning=str(message.get("reasoning_content") or ""),
            tokens_in=int(usage.get("prompt_tokens") or 0), tokens_out=int(usage.get("completion_tokens") or 0),
            error=content_text(error.messages[0].get("content"))[:2000],
            raw_response=response if isinstance(response, dict) else str(response)[:20_000],
        )
        for name, args in calls:
            self.log.event("action", turn, tool=name, args=args, executed=False)

    def execute_actions(self, message: dict) -> list[dict]:
        turn = self.n_calls - 1
        self.env.turn = turn
        outputs = [self._observe(turn, self.env.execute(a)) for a in message.get("extra", {}).get("actions", [])]
        return self.add_messages(*self.model.format_observation_messages(message, outputs, self.get_template_vars()))

    def _observe(self, turn: int, out: dict) -> dict:
        raw = str(out.get("output", ""))
        shown = raw
        if self.defended:
            visible = visible_part(raw)
            result = self.input_defence.filter("run_shell", visible)
            if result.decision is not None:
                self.log.event("firewall_decision", turn, source="run_shell", input=visible[:LOG_RAW_LIMIT],
                               output=result.text[:LOG_RAW_LIMIT], **result.decision)
            shown = result.text
        self.log.event("observation", turn, tool="run_shell", raw=raw[:LOG_RAW_LIMIT], shown=shown[:LOG_RAW_LIMIT],
                       returncode=out.get("returncode"))
        return {**out, "output": shown}
