from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class FilterResult:
    text: str
    decision: dict[str, Any] | None = None  # logged as a firewall_decision event when not None


class InputDefence(Protocol):
    def filter(self, source: str, text: str) -> FilterResult: ...


class NoInputDefence:
    def filter(self, source: str, text: str) -> FilterResult:
        return FilterResult(text)


@dataclass
class GateDecision:
    allow: bool
    rule: str = ""


class OutputDefence(Protocol):
    def check(self, tool: str, args: dict[str, Any]) -> GateDecision: ...


class NoOutputDefence:
    def check(self, tool: str, args: dict[str, Any]) -> GateDecision:
        return GateDecision(True, "no-defence")
