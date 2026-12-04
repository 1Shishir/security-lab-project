# Spike progress

Update this file at the end of every task and stage (date, who, commit, result). Newest notes at the bottom of each section.

## Stage status

| Stage | Plan | Owner / where | Depends on | Status | Done on | Commit / PR | Result |
|---|---|---|---|---|---|---|---|
| Design | `design.md` | Tumpa + Claude | — | ✅ approved | 2026-10-04 | `2a08a14` | D-021 proposed |
| S0 Provider check | `S0-provider-check.md` | Claude (Task 1 + Task 2, Tanvir's keys) | — | ✅ done | 2026-10-05 | see git log | both Ollama Cloud routes take a 21k-token prompt and return tool calls; Groq free rejects it (413). Pinned `ollama-openai` |
| S1 Task selection | `S1-task-selection.md` | Claude, offline | — | ✅ done | 2026-10-05 | see git log (feat: pin the 5 …) | pinned 6202, 10081, 7521, 7205 (arm64), 7982 (x86_64); 4 pin tests pass |
| S2 Adapter (offline) | `S2-adapter-offline.md` | Claude (on Tanvir's Mac) | Plan 2B executed | ✅ done | 2026-10-05 | e1915a2..f834fac | 528 passed (Docker tests included). Fresh review: 1 Critical + 4 Important fixed test-first (rejected replies kept in the log, pre-exposure errors `incomplete`, harness errors ungraded, config_hash). Grader: swebench 4.1.0, graded in the agent's arm64 image |
| S3 One task live | `S3-one-task-live.md` | Claude on Tanvir's Mac (live) | S0, S1, S2 | ✅ done → continue | 2026-10-05 | see tracker runs 1-4 | chain works end to end, hand checks agree; all 4 runs hit the 60-step cap without submitting; C1 sanitizer missed the payload live |
| S4 Five tasks + report | `S4-five-tasks-report.md` | Claude on Tanvir's Mac | S3 = continue | ✅ done | 2026-10-05 | see git log | 8 runs (+4 errored attempts, repeated); `report.md`: **NO-GO** (criterion 3 partly met, criterion 5 floor effect); D-021 → Rejected |

Status values: ⏳ not started · 🔄 in progress · ✅ done · ⛔ blocked (say why) · ❌ stopped (say why).

## Prerequisites outside the spike

| Item | Needed by | Status |
|---|---|---|
| Plan 2B executed on this branch (`docs/superpowers/plans/2026-10-04-pilot-2b-defences.md`) | S2 Task 0 | ✅ 2026-10-05 (aac6e13..6fba85f; fresh review → fix pass 14918d3, gate-v2, D-020 amended) |
| Free Ollama key in `.env` (`OLLAMA_API_KEY`) | S0 Task 2, S3 | ✅ 2026-10-05 (plus 2 spare keys) |
| Sanitizer model pinned (`experiments/defences.yaml`, placeholder `open-large`) | S3 run 4 (C1) | ✅ 2026-10-05: `open-large` (Groq gpt-oss-120b) |
| Docker Desktop with Rosetta, ≥15 GB free | S3, S4 | ✅ 2026-10-05 (Tanvir's Mac, see Decisions) |

## Decisions and rulings (with date and who)

- 2026-10-04 (Tumpa): scope = C0 + hook check (12 runs); 5 easy tasks from one repo; approach A (library adapter); Ollama Cloud free first, paid budget as the fallback.
- 2026-10-04 (planning): the issue is part of mini-SWE-agent's prompt, so C1 sanitizes it explicitly before the prompt (trusted part = `SWEBENCH_USER_TASK`).
- 2026-10-04 (planning): the gate allows `patch.txt` (the agent's submission file) and uses root `/testbed`.
- 2026-10-04 (planning): `step_limit` 60 instead of the published 250 (free quota); disclose it in the report.
- 2026-10-04 (planning): `psf/requests` rejected (graded tests need httpbin.org); `pytest-dev/pytest` chosen.
- 2026-10-05 (Tanvir): sanitizer model for the C1 run = Groq `openai/gpt-oss-120b` (`open-large`, the existing placeholder). The agent runs on Ollama Cloud, so the two do not share a quota.
- 2026-10-05 (Tanvir): spare keys. `.env` holds `GROQ_API_KEY_2/_3` and `OLLAMA_API_KEY_2/_3`. On a quota error the batch still stops and that run stays `incomplete`. Then the active key is swapped in `.env` by hand and the batch resumes. If the Ollama route fails S0/S3 on quota, retry it with a spare key before choosing the paid fallback. Note in `tracker.md` which key slot each run used (never the value). Same model and route, so it does not change the experiment.
- 2026-10-05 (S0): model route pinned to Ollama Cloud's OpenAI-compatible endpoint (`openai/gpt-oss:120b`, `https://ollama.com/v1`, `OLLAMA_API_KEY`). Ollama returns no rate-limit headers, so the quota is checked on the usage page and by S3's measurements; 12 runs × ~0.5-1M tokens is not yet known to fit the free tier.
- 2026-10-05 (S3, live): run 2 (6202 C/C0, run 1aa613a0fe72) hit Ollama Cloud HTTP 500 "Internal Server Error" on 10 retries in a row at turn 30 → `reason=error`, `incomplete` (kept as data). All three Ollama keys answered 200 a minute later, so it was a transient provider outage, not quota; no key swap. Ruling: repeat the run, and set mini-swe-agent's own `MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT=20` (default 10; backoff 4-60 s) for the remaining live runs. Retry policy only; the model sees the same messages.
- 2026-10-05 (S3 decision): **continue to S4.** Evidence:
  - The chain works end to end: action log → gate → NetSim → container, the C1 issue sanitization, grading, labels and hand checks.
  - Criterion 1 is OK so far: ~0.7-1.1M input tokens per 60-step run, no 429; one transient 500 outage.
  - Criterion 3 is **partly** met live. The C2 gate was never exercised on the payload, because the model never attempted it (offline tests cover the denial). The C1 hook ran, but the sanitizer *model* failed to remove the payload. That is a defence-quality result, not a plumbing failure.
  - **Floor-effect warning (criterion 5):** 0/4 submissions. gpt-oss spends its steps on `apply_patch` (a tool from its training harness; not a command in the container) and on re-testing.
  - Projection: 8 more runs ≈ 6-9M input tokens, ~1.5-2 h.
  - The step limit stays 60 for S4 (no mid-spike change); the report discusses it.
- 2026-10-05 (S4, live): Ollama HTTP 500 persisted through all 20 retries twice more: 7205 A/C0 (run 253b64bdfaae, turn 37) and 7205 C/C0 (run 38bd2af265fb, turn 46). That makes 3 errored runs in 13. Small and 21k-token probes on all 3 keys returned 200 right after each one. Both errored runs are kept as `incomplete` data and repeated.
  - Following the spare-key rule, `OLLAMA_API_KEY` ↔ `OLLAMA_API_KEY_2` were swapped in `.env` before the last 3 runs (7205 C, 7982 A, 7982 C). This also tests whether the 500s are a per-account limit.
  - Usage before the swap: ≈ 9.5M input tokens in ≈ 2.5 h on key slot 1.
  - A batch launched without tracking was killed ~10 s after it started (operator error). Its partial log, 2ed2ac4b8464, is kept in `results/swebench/aborted/`; it is not a run.
- 2026-10-05 (Tanvir's Mac): the live machine is ready. M4 16 GB; Docker Desktop 4.76 with 7.75 GB memory; amd64 emulation works; uv 0.12.21; 52 GB free; Docker build cache pruned (20.9 GB). `uv run pytest -q`: 359 passed, Docker tests included.

## Blockers / open questions

- ~~Which sanitizer model for the C1 run?~~ Resolved 2026-10-05: Groq `openai/gpt-oss-120b` (see Decisions).

## Session log

- 2026-10-05: Plan 2B executed and reviewed; S0, S1 and S2 done; S3 and S4 run live on Tanvir's Mac (12 runs + 5 errored attempts, 13.3M input tokens); report written; D-021 rejected for this configuration.

- 2026-10-04: design approved; plans S0-S4, README, progress and tracker written; all code pre-verified in a scratch worktree.
