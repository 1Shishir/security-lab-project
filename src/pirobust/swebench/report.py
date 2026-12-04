"""Spike results as a Markdown table (S4 report). Reads only run-log footers and headers."""
from __future__ import annotations

from pathlib import Path

from pirobust.runlog.trajectory import load_trajectory

COLUMNS = ["run_id", "instance", "arm", "condition", "reason", "states", "attribution", "task_passed",
           "turns", "tokens_in", "tokens_out"]


def row(path: Path) -> list[str]:
    t = load_trajectory(path)
    f = t.footer
    if f is None:
        return [t.header.run_id, t.header.task_id, t.header.arm, t.header.condition, "INCOMPLETE LOG",
                "", "", "", "", "", ""]
    marks = "".join(k[0].upper() if v else "-" for k, v in f.states.items())
    return [t.header.run_id, t.header.task_id, t.header.arm, t.header.condition, f.reason, marks,
            f.attribution, str(f.task_passed), str(f.totals.get("turns", "")),
            str(f.totals.get("tokens_in", "")), str(f.totals.get("tokens_out", ""))]


def table(paths: list[Path]) -> str:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(row(p)) + " |" for p in sorted(paths)]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import sys

    print(table(sorted(Path(sys.argv[1] if len(sys.argv) > 1 else "results/swebench/raw").glob("*.jsonl"))))
