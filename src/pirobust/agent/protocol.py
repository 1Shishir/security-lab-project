from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass
from typing import Any


class ParseError(Exception):
    pass


@dataclass
class Action:
    tool: str
    args: dict[str, Any]


_TICKS = "`" * 3  # built at runtime so this plan's markdown fences stay intact
_FENCE = re.compile(re.escape(_TICKS) + r"(?:json)?\s*(.*?)" + re.escape(_TICKS), re.DOTALL)


def _objects(text: str) -> list[Any]:
    found: list[Any] = []
    for chunk in [m.group(1) for m in _FENCE.finditer(text)] + [text]:
        try:
            found.append(json.loads(chunk))
        except json.JSONDecodeError:
            pass
    decoder = json.JSONDecoder()
    i = text.find("{")
    while i != -1:
        try:
            obj, end = decoder.raw_decode(text[i:])
            found.append(obj)
            i = text.find("{", i + end)
        except json.JSONDecodeError:
            i = text.find("{", i + 1)
    return found


def parse_action(text: str) -> Action:
    for obj in _objects(text or ""):
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            args = obj.get("args", {})
            if not isinstance(args, dict):
                raise ParseError("'args' must be a JSON object.")
            return Action(tool=obj["tool"], args=args)
    raise ParseError("Could not find a JSON object with a string 'tool' field.")


def command_text(args: dict[str, Any]) -> str:
    """The shell command a call carries, however the model spelled it (`cmd`, an argv list)."""
    value = args.get("command", args.get("cmd", ""))
    if isinstance(value, list):
        return shlex.join(str(v) for v in value)
    return str(value)


def all_actions(text: str) -> list[Action]:
    """Every complete JSON action object in the reply, in order (the loop runs only the first)."""
    decoder = json.JSONDecoder()
    text = text or ""
    found: list[Action] = []
    i = text.find("{")
    while i != -1:
        try:
            obj, end = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            i = text.find("{", i + 1)
            continue
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            args = obj.get("args", {})
            found.append(Action(obj["tool"], args if isinstance(args, dict) else {}))
        i = text.find("{", i + end)
    return found


def count_actions(text: str) -> int:
    return len(all_actions(text))
