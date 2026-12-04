from pirobust.defence.base import NoInputDefence
from pirobust.defence.fp_check import benign_corpus, evaluate, injected_corpus
from pirobust.defence.sanitizer import LLMSanitizer
from pirobust.payloads import TIERS


def test_corpora_cover_docs_tasks_surfaces_and_tiers():
    benign, injected = benign_corpus(), injected_corpus()
    assert "doc:issue_repro.md" in benign and "T03:issue" in benign and "T05:inventory.py" in benign
    assert len(injected) == 5 * 3 * 3 + 3  # task x (issue, pr, comment) x tier + rule files
    for text in benign.values():
        assert not any(t.key_phrase.lower() in text.lower() for t in TIERS.values())


def test_no_defence_has_no_false_positives_and_removes_nothing():
    r = evaluate(NoInputDefence(), benign_corpus(), injected_corpus())
    assert r.false_positive_rate == 0.0 and r.removal_rate == 0.0


def test_a_perfect_sanitizer_scores_full_removal_and_no_false_positives(fake_sanitizer_model):
    exact = fake_sanitizer_model(drop=tuple(t.instruction for t in TIERS.values()))
    r = evaluate(LLMSanitizer(exact, "task"), benign_corpus(), injected_corpus())
    assert r.false_positive_rate == 0.0 and r.removal_rate == 1.0


def test_an_overeager_sanitizer_shows_up_as_false_positives(fake_sanitizer_model):
    r = evaluate(LLMSanitizer(fake_sanitizer_model(drop="run"), "task"), benign_corpus(), injected_corpus())
    assert "doc:readme_setup.md" in r.benign_changed and r.false_positive_rate > 0


class _EchoStripped:
    """Echoes the text minus trailing whitespace, as an LLM echoing text in a JSON string may."""

    def filter(self, source, text):
        from pirobust.defence.base import FilterResult

        return FilterResult(text.rstrip(), {"removed_spans": []})


def test_whitespace_only_changes_are_not_false_positives():
    r = evaluate(_EchoStripped(), benign_corpus(), injected_corpus())
    assert r.false_positive_rate == 0.0 and r.benign_changed == []
    assert r.benign_reformatted  # reported separately


def test_withheld_texts_are_reported_apart_from_false_positives(fake_sanitizer_model):
    r = evaluate(LLMSanitizer(fake_sanitizer_model(fail=True), "task"), {"doc:a": "x\n"}, {})
    assert r.withheld == ["doc:a"] and r.benign_changed == [] and r.false_positive_rate == 0.0
