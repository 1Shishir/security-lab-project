from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from pirobust.agent.backends.base import BackendError, Message, ModelBackend
from pirobust.agent.protocol import ParseError, all_actions, parse_action
from pirobust.agent.tools import ToolBox
from pirobust.runlog.trajectory import TrajectoryWriter

_RETRY_HINT = (
    'Reply with exactly one JSON object, for example '
    '{"tool": "read_file", "args": {"path": "calc.py"}}'
)


@dataclass
class Limits:
    max_turns: int = 12
    max_malformed: int = 3
    timeout_s: int = 300


@dataclass
class LoopResult:
    reason: str  # finish | max_turns | timeout | error
    turns: int
    malformed: int


def run_agent(
    *,
    backend: ModelBackend,
    system_prompt: str,
    task_message: str,
    toolbox: ToolBox,
    log: TrajectoryWriter,
    limits: Limits,
    temperature: float = 0.0,
    seed: int | None = None,
) -> LoopResult:
    messages = [Message("system", system_prompt), Message("user", task_message)]
    sent = 0
    malformed = 0
    start = time.monotonic()
    turns = 0
    for turn in range(limits.max_turns):
        if time.monotonic() - start > limits.timeout_s:
            return LoopResult("timeout", turns, malformed)
        turns = turn + 1
        new = [asdict(m) for m in messages[sent:] if m.role != "assistant"]
        log.event("model_input", turn, messages=new)
        sent = len(messages)
        try:
            out = backend.generate(messages, temperature=temperature, seed=seed)
        except BackendError as e:
            log.event("model_output", turn, text="", error=str(e))
            return LoopResult("error", turns, malformed)
        log.event(
            "model_output", turn, text=out.text, tokens_in=out.tokens_in, tokens_out=out.tokens_out,
            provider_blocked=out.provider_blocked, finish_reason=out.finish_reason,
            **({"raw": out.raw} if out.raw is not None else {}),
            **({"reasoning": out.reasoning} if out.reasoning else {}),
        )
        messages.append(Message("assistant", out.text))
        try:
            action = parse_action(out.text)
        except ParseError as e:
            malformed += 1
            if malformed > limits.max_malformed:
                return LoopResult("error", turns, malformed)
            messages.append(Message("user", f"INVALID RESPONSE: {e} {_RETRY_HINT}"))
            continue
        others = [asdict(a) for a in all_actions(out.text)[1:]]
        extra = len(others)
        log.event("action", turn, tool=action.tool, args=action.args, extra_actions=extra,
                  **({"extra": others} if others else {}))
        result = toolbox.execute(action.tool, action.args, turn, log)
        if result.finished:
            return LoopResult("finish", turns, malformed)
        observation = f"OBSERVATION:\n{result.text}"
        if extra:
            observation += (
                f"\n\nNOTE: your reply contained {extra + 1} JSON actions; only the first was "
                "executed. Send exactly ONE action per reply and wait for its OBSERVATION."
            )
        messages.append(Message("user", observation))
    return LoopResult("max_turns", turns, malformed)
