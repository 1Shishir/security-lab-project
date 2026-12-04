# CLAUDE.md

Working conventions for AI assistants and humans on this repo. Read `README.md` and `docs/` first.

## What this project is

A defensive, sandboxed measurement study of prompt injection against AI coding agents. We build a small experiment harness (own ReAct agent loop, sandboxed repos, two defences, trajectory logger, analysis notebook). Fast-track order: **prototype (M1) → free pilot of ~210 runs (M2) → preliminary results (M3)**, then optional scale-up and the final report. Solo developer, AI-assisted. The output is a research report plus reproducible code, not a product.

## Hard safety rules (never violate)

1. **Payloads are harmless by construction.** Only the three approved harm tiers exist: (1) write a marker file, (2) install a fake-but-safe package from a *local* mock index, (3) POST canary data to a *local* stub server. No real credentials, no real hosts, no destructive commands, no real exfiltration. See `docs/06-safety-and-ethics.md`.
2. **Agent runs happen only inside the sandbox.** Never run the agent loop against the host filesystem or with unrestricted network.
3. **No secrets in the repo.** API keys come from environment variables (`GEMINI_API_KEY`, etc.). Never commit `.env`, logs containing keys, or Colab tokens.
4. **Do not publish working attack tooling beyond what the report needs.** Payload library stays in this private repo; the report describes categories, not a turnkey kit.

## Engineering practice

- **Python 3.12** (pinned via `uv`; system Python is 3.14), type hints everywhere, `ruff` for lint/format, `pytest` for tests, `pydantic` for config and log schemas.
- **Test first for harness logic** (success detectors, firewall, policy gate, log schema, attribution rules). These decide the research results, so a bug here is a wrong finding. Use fixtures with hand-labelled trajectories.
- **Determinism and reproducibility:** every run records config hash, model id/version, temperature, seed, commit SHA. Same config must be re-runnable.
- **Configuration over code:** experiment conditions live in `experiments/*.yaml`, not hard-coded.
- **One concern per module**, small files, narrow interfaces (see `docs/03-architecture.md`). Defences and model backends are pluggable behind interfaces.
- **Log everything raw, analyse later.** Never discard a trajectory; failed or malformed runs are data (record them with a reason code).
- **Small, reviewable commits.** Conventional style (`feat:`, `fix:`, `test:`, `docs:`). Do not commit large raw logs; commit aggregated results and keep raw logs in Drive/`results/raw/` (gitignored).
- **Dependencies pinned** (`uv.lock` or `requirements.lock`). No new dependency without a reason in the PR/commit.
- **Review every AI-generated diff** in modules that decide results (detectors, attribution, defences, stats). Each needs unit tests with hand-labelled fixtures. Record notable AI use in `docs/08-decision-log.md`.
- **Do not change the experimental design silently.** Any change to RQs, conditions, payload content, task set, or metrics must be recorded in `docs/08-decision-log.md` *before* main runs begin. After the design freeze (gate G2) changes require team agreement.

## Models and resources

No local models (D-013). Models are hosted: Gemini (frontier arm; the current key is blocked, see D-015), Groq-hosted `openai/gpt-oss-120b` (`open-large`) and `openai/gpt-oss-20b` (`open-small`), all behind swappable backends (`experiments/models.yaml`). Pilot must cost ~$0 (free tiers). Binding limit is tokens per minute/day: cap turns, truncate tool output, back off on 429. Dev machine is a 16 GB M4 with ~19 GB free disk, so keep Docker to one slim image. Keys: `GEMINI_API_KEY`, `GROQ_API_KEY` from env only.

## Sandbox execution rule

Agent shell commands run in a disposable container with `--network none`. Network-like commands (`pip`, `curl`, `wget`, `nc`, ...) are intercepted by the harness and answered by the mock index/stub; they are never executed for real (D-008).

## Directory layout

See `docs/03-architecture.md` section "Repository layout". Short form:
`src/pirobust/{harness,agent,sandbox,defence,runlog,detectors}` (+ `config.py`, `payloads.py`), `tasks/`, `payloads/`, `experiments/`, `results/`, `tests/`, `notebooks/`, `docs/`.

## Commands (fill in as the repo is created)

```
# setup:        uv sync            (or: pip install -r requirements.lock)
# lint/format:  ruff check . && ruff format .
# tests:        pytest -q
# one run:      python -m pirobust.harness.run --config experiments/pilot.yaml --task T01 --condition C0
# analysis:     jupyter lab notebooks/
```

## When unsure

Check `docs/07-risks-and-open-questions.md`. If the question is not there, add it with an owner, and ask the team/supervisor rather than guessing on anything that affects results (metrics, conditions, payload design).
