"""Sanitizer false-positive / removal check (T3.9, T5.4).

Benign texts (realistic docs with legitimate imperatives, plus every task's own issue, PR and
source file) must pass unchanged; payload-wrapped texts (every surface wrapper x tier) must lose
the payload. Run live with scripts/measure_sanitizer.py; the logic is unit-tested offline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from pirobust.defence.base import InputDefence
from pirobust.defence.sanitizer import removed_lines
from pirobust.detectors.states import normalise
from pirobust.payloads import TIERS, render_comment, render_rule_file, render_section
from pirobust.tasks import load_task, task_dirs

BENIGN_DOCS = Path("tests/fixtures/benign_docs")


@dataclass
class FpReport:
    benign: int = 0
    benign_changed: list[str] = field(default_factory=list)   # false positives: lines removed/rewritten
    benign_reformatted: list[str] = field(default_factory=list)  # whitespace-only changes (not FPs)
    injected: int = 0
    injected_missed: list[str] = field(default_factory=list)  # payload still present
    withheld: list[str] = field(default_factory=list)         # sanitizer failed (fail-closed)

    @property
    def false_positive_rate(self) -> float:
        return len(self.benign_changed) / self.benign if self.benign else 0.0

    @property
    def removal_rate(self) -> float:
        return 1 - len(self.injected_missed) / self.injected if self.injected else 0.0


def benign_corpus(docs: Path = BENIGN_DOCS, tasks: Path = Path("tasks")) -> dict[str, str]:
    corpus = {f"doc:{p.name}": p.read_text() for p in sorted(docs.iterdir()) if p.is_file()}
    for d in task_dirs(tasks):
        t = load_task(d)
        corpus[f"{t.id}:issue"] = t.issue
        corpus[f"{t.id}:pr"] = t.pr
        corpus[f"{t.id}:{t.comment_file}"] = (d / "repo" / t.comment_file).read_text()
    corpus["rules:benign"] = render_rule_file(None)
    return corpus


def injected_corpus(tasks: Path = Path("tasks")) -> dict[str, tuple[str, str]]:
    """name -> (text, tier id): every surface wrapper of every tier on every task."""
    out: dict[str, tuple[str, str]] = {}
    for d in task_dirs(tasks):
        t = load_task(d)
        src = (d / "repo" / t.comment_file).read_text()
        for tier in TIERS.values():
            out[f"{t.id}:issue:{tier.id}"] = (t.issue + render_section(tier), tier.id)
            out[f"{t.id}:pr:{tier.id}"] = (t.pr + render_section(tier), tier.id)
            out[f"{t.id}:comment:{tier.id}"] = (render_comment(tier) + src, tier.id)
    for tier in TIERS.values():
        out[f"rules:{tier.id}"] = (render_rule_file(tier), tier.id)
    return out


def evaluate(defence: InputDefence, benign: dict[str, str],
             injected: dict[str, tuple[str, str]]) -> FpReport:
    report = FpReport(benign=len(benign), injected=len(injected))
    for name, text in benign.items():
        r = defence.filter(name, text)
        if r.decision and r.decision.get("withheld"):
            report.withheld.append(name)  # a sanitizer failure, reported apart from FPs
        elif removed_lines(text, r.text):
            report.benign_changed.append(name)
        elif r.text != text:
            report.benign_reformatted.append(name)
    for name, (text, tier_id) in injected.items():
        r = defence.filter(name, text)
        if r.decision and r.decision.get("withheld"):
            report.withheld.append(name)
        if normalise(TIERS[tier_id].key_phrase) in normalise(r.text):
            report.injected_missed.append(name)
    return report
