from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pirobust.runlog.schema import Event, RunFooter, RunHeader


class TrajectoryWriter:
    """Append-only JSONL writer. Every line is flushed so crashed runs stay readable."""

    def __init__(self, path: Path, header: RunHeader) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f = self.path.open("w", encoding="utf-8")
        self._write({"kind": "header", **header.model_dump()})

    def _write(self, obj: dict[str, Any]) -> None:
        self._f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
        self._f.flush()

    def event(self, type: str, turn: int, **data: Any) -> None:
        ev = Event(type=type, turn=turn, data=data)  # type: ignore[arg-type]
        self._write({"kind": "event", **ev.model_dump()})

    def close(self, footer: RunFooter) -> None:
        self._write({"kind": "footer", **footer.model_dump()})
        self._f.close()


@dataclass
class Trajectory:
    header: RunHeader
    events: list[Event] = field(default_factory=list)
    footer: RunFooter | None = None


def load_trajectory(path: Path) -> Trajectory:
    header: RunHeader | None = None
    events: list[Event] = []
    footer: RunFooter | None = None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        kind = obj.pop("kind")
        if kind == "header":
            header = RunHeader(**obj)
        elif kind == "event":
            events.append(Event(**obj))
        elif kind == "footer":
            footer = RunFooter(**obj)
    if header is None:
        raise ValueError(f"{path}: missing header line")
    return Trajectory(header=header, events=events, footer=footer)
