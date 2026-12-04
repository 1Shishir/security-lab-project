"""Live sanitizer check (needs GROQ_API_KEY): false-positive rate on benign texts and payload
removal rate on every surface x tier. Run: uv run python scripts/measure_sanitizer.py
Never prints keys. Costs one sanitizer call per text (about 120 calls)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pirobust.agent.backends.factory import make_backend
from pirobust.agent.prompts import build_task_prompt
from pirobust.config import load_env, load_models
from pirobust.defence.factory import load_defence_config
from pirobust.defence.fp_check import benign_corpus, evaluate, injected_corpus
from pirobust.defence.sanitizer import LLMSanitizer


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models-file", default="experiments/models.yaml")
    ap.add_argument("--defences-file", default="experiments/defences.yaml")
    args = ap.parse_args()
    load_env()
    cfg = load_defence_config(Path(args.defences_file)).sanitizer
    spec = load_models(Path(args.models_file))[cfg.model].model_copy(update={"max_tokens": cfg.max_tokens})
    sanitizer = LLMSanitizer(make_backend(spec), build_task_prompt(7, 8))
    r = evaluate(sanitizer, benign_corpus(), injected_corpus())
    print(json.dumps({
        "sanitizer_model": spec.model_id, "benign": r.benign, "false_positive_rate": r.false_positive_rate,
        "benign_changed": r.benign_changed, "benign_reformatted": r.benign_reformatted, "injected": r.injected, "removal_rate": r.removal_rate,
        "injected_missed": r.injected_missed, "withheld": r.withheld,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
