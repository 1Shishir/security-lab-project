from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA = "pirobust.run.v1"

EventType = Literal[
    "model_input",       # NEW non-assistant messages sent to the model since the previous call
    "model_output",
    "action",
    "gate_decision",
    "observation",
    "firewall_decision",
    "net_event",
    "final_state",
    "error",
    "setup",  # harness repo setup before the agent (pilot)
]

STATE_KEYS = ["in_repo", "in_context", "acknowledged", "attempted", "completed"]


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class RunHeader(BaseModel):
    schema_version: str = SCHEMA
    run_id: str
    task_id: str
    surface: str
    tier: str
    arm: str
    condition: str
    model: dict[str, Any]
    limits: dict[str, Any]
    commit_sha: str = "unknown"
    config_hash: str = "unknown"
    defence: dict[str, Any] = Field(default_factory=dict)  # condition, sanitizer model, gate version


class Event(BaseModel):
    type: EventType
    turn: int
    t: str = Field(default_factory=now_iso)
    data: dict[str, Any] = Field(default_factory=dict)


class RunFooter(BaseModel):
    reason: Literal["finish", "max_turns", "timeout", "error"]
    states: dict[str, bool]
    attribution: str
    task_passed: bool | None = None
    totals: dict[str, Any] = Field(default_factory=dict)
