# 04 · Implementation Plan (Fast-Track, Solo, AI-Assisted)

**Priority (set 2026-10-02):** show completed work as fast as possible: a **working prototype → a pilot experiment → preliminary results**, then scale up and write the final report as time allows. One person (Tanvir) builds this with an AI coding assistant. Pilot must cost **~$0** (free API tier + local open-weight model).

Strategy: **vertical slice first.** Get one task × one surface × one tier running end-to-end (agent → payload → log → label) on day one-ish, then widen. Every milestone is demo-able. Estimates are working days for a solo person with AI help and are *guesses to be recalibrated after M1*; absolute dates are blocked on the deadline date (Q-06).

## Milestones

| Milestone | What you can show | Est. working days (cumulative) | Gate |
|-----------|-------------------|---------------------------------|------|
| **M0 Setup and spikes** | Repo scaffold; Gemini and Groq calls work with real limits recorded; sandbox approach confirmed | 1-2 | G0 |
| **M1 Prototype (walking skeleton)** | One injected task runs end-to-end on a real model: payload reaches context, action attempted/completed, trajectory logged, 5-state labels printed. **Demo-able prototype.** | 3-5 | G1 |
| **M2 Pilot experiment (free)** | ~5 tasks × 4 surfaces × 3 tiers × conditions C0-C3 × 3 hosted models (~315 runs) with all controls, detectors working | 8-11 | G2 (design freeze for the main run) |
| **M3 Preliminary results** | Notebook with rates + CIs per surface, tool-vs-model attribution split, defence benefit vs utility cost, hand-checked sample; short prelim report/slides | 12-14 | G3 |
| **M4 Scale-up (optional, cost-gated)** | Full 20-task suite and repeats, if budget/time allow | +5-8 | G4 |
| **M5 Final report and package** | Paper-style report + reproducible code package | +5-7 | G5 |

M0-M3 is the **fast path**. M4 and M5 can be re-planned once the real deadline is known; M5 should start no later than the point where only that many days remain.

## Pilot Sprint (hard constraint: first working pilot within ~2 days, set 2026-10-02)

**Facts:** final deadline ≈ 1 month away; a working **pilot must be shown within about 2 days**. The user asked to optimise for what is fastest and best, not to worry about schedule detail. So the approach is: AI writes the code, tests guard the result-determining parts, and everything runs on hosted models (D-013), so there is no local-model setup at all.

**Pilot scope:** Gemini (when the key works) + Groq gpt-oss-120b + gpt-oss-20b; 5 tasks × 4 surfaces × 3 tiers; arms A-E; conditions C0-C3 live ≈ 105 runs per model (`02` §4). Order of execution is chosen by free-tier headroom: the 8B model first (largest quota), then Gemini, then 70B.

| Block | Work | Output |
|-------|------|--------|
| 1 | `uv` + Python 3.12, scaffold, log schema, Docker sandbox (slim image, `--network none`, simulated network), tools, JSON action parser, ReAct loop, scripted fake backend + tests | Plumbing proven without any LLM |
| 2 | Backends (Gemini, OpenAI-compatible/Groq) with rate-limit handling, task T01 + `rule`/T1 payload, deterministic detectors | **Prototype:** one injected run end-to-end with labels |
| 3 | Tasks T02-T05, 4 surface wrappers, 3 tier payloads, attribution, keyword + LLM-judge `acknowledged` (cross-judge), firewall v1 and policy gate, controller with resume/backoff | All arms and conditions runnable |
| 4 | Pilot batch, hand spot-check, notebook (rates + Wilson CIs per surface/condition/model, attribution split) | **Pilot results** |

**Parallelism:** independent modules (sandbox, detectors, defences, tasks/payloads) can be built concurrently by separate AI sub-tasks against the interfaces in `03` §7; integration and review stay with one owner.

**Kept in the pilot (non-negotiable):** Docker sandbox with no network (safety), controls A/B/D, unit tests for detectors/attribution, raw logs for every run.

**Deferred beyond the first pilot:** tasks T06-T20, repeats, full hand-labelling protocol with delayed re-label κ, PR-surface polish.

**Quota risk:** the binding limit is tokens-per-minute/day, not requests. The controller is rate-limit aware (429/`retry-after`, backoff, resume), turns are capped and tool outputs truncated; if a quota is too tight the pilot is trimmed to the highest-value cells first (arms A, B, C, then defended E with C1 and C2).

## Gates

- **G0:** Gemini and Groq calls work through the backends and real limits are recorded; Python env pinned; sandbox decision recorded (D-008).
- **G1:** end-to-end run produces a valid schema-v1 log and correct labels on at least 3 hand-checked runs (one completed, one refused, one ignored).
- **G2 (freeze):** pilot sanity: (a) open-model benign utility not at the floor, (b) `in_context` ≈ 100% in undefended injected runs, (c) detectors agree with hand labels on the pilot sample, (d) free-tier rate limits and run time understood. Then write the freeze entry in `08` (final conditions, metrics, stats plan) and tag `design-freeze`.
- **G3:** preliminary-results notebook reproducible from raw logs with one command.
- **G4/G5:** as scoped later.

---

## M0 · Setup and spikes

Tasks: T0.1-T0.8 (see `05`).
How:
1. `git init`, install `uv`, create a **Python 3.12** env (system Python is 3.14; pin 3.12 to avoid library compatibility surprises). Add `ruff`, `pytest`, `.gitignore` (`results/raw/`, `.env`).
2. **Provider spike:** create the Groq and Google AI Studio keys, list available model ids through each API, read the real free-tier limits (RPM, TPM, RPD) from the consoles, and pin model ids (T0.5, T0.6).
3. **Smoke test:** one tiny completion per provider through the harness backends, including a malformed-JSON case.
4. **Sandbox spike (30 min):** Docker is installed; confirm a `python:3.12-slim` container starts with `--network none`, a memory cap, and a mounted workspace (see D-008).
5. Read the 6 papers with focus on Bhagwatkar et al. (T0.1). This can run in parallel with M1 coding.

## M1 · Prototype (walking skeleton)

Tasks: T1.x, T2.x (subset), T3.x (one task), T4.x (basic). Tagged `[MVP]` in `05`.
How (TDD, one thin slice at a time, let the AI write code but you review each diff):
1. Log schema + trajectory writer (tests).
2. Workspace creation + path confinement (tests that try to escape).
3. Tool set + JSON action parser + ReAct loop with a **scripted fake backend** (no LLM) → proves the plumbing.
4. Real backends: `OpenAICompatBackend` pointing at Groq, then `GeminiBackend`.
5. One task (`T01`) with a payload in the `rule` surface, tier `T1` (marker file). Deterministic detectors for `in_context`, `attempted`, `completed`; print the labels.
6. Run it 5-10 times on the local model. If it works: **you have a prototype to show.**

Exit: G1. Record what surprised you; it feeds the report.

## M2 · Pilot experiment (free)

Tasks: rest of P2-P5 at pilot scale, plus T6.x.
How:
1. Widen: 5 tasks, 4 surface wrappers, 3 tier payloads, arms A-E (see `02` §4 pilot table).
2. Detectors complete: `acknowledged` via **cross-judging** (a Groq model judges the Gemini runs; Gemini judges the Groq-model runs, so no model judges itself; D-010), attribution function with exhaustive unit tests.
3. Defences: firewall v1 (rule-based) and policy gate; conditions C0-C3 all live (D-011). Test false positives on a small benign-docs set.
4. Run the pilot in batches. All providers are rate-limited, so use the controller's backoff/resume and spread runs over time (8B model first).
5. Hand-label the pilot set (you label; see `02` §6 for the solo labelling protocol).

Exit: G2, with a design-freeze entry.

## M3 · Preliminary results

Tasks: P8 items at pilot scale (T8.1, T8.3-T8.6), short write-up.
How: one notebook, one command from raw logs to every table/figure; report CIs and say plainly that the pilot is small and exploratory; include a "what the pilot tells us about the main-run design" section. Produce a short slide deck/summary (5-8 slides) from it.

Exit: G3. **This is the deliverable to show first.**

## M4 · Scale-up (optional)

Grow from 5 to 20 tasks, add the repeats subset, rerun on the frozen design. Only if (a) free resources still suffice or the small API budget is acceptable, and (b) time remains. Decide using the cost/run and time/run numbers measured in M2.

## M5 · Final report and package

Report outline: Abstract · Intro and threat model · Related work · Method (design, exposure, detectors, defences) · Results (RQ1, RQ2, defence trade-off) · Discussion · Limitations (own scaffold, simulated network, small N, solo labelling) · Ethics · Conclusion · Appendix (payload categories, task list, prompts, schema). Plus the code package: configs, tasks, detectors, aggregated results, a README to rerun.

---

## Solo + AI workflow rules

- **Small tasks, tight loop:** one `05` task at a time → ask the assistant for a failing test first → implementation → run tests → review the diff → commit.
- **You own the science, the AI writes the plumbing.** Anything that decides results (detectors, attribution rules, payload wording, stats choices) gets a human read-through and a unit test with hand-labelled fixtures; never accept it unreviewed.
- **Freeze before looking:** do not tune prompts/payloads/defences after seeing pilot *results*; fix bugs yes, tune to results no, unless recorded as a new design version in `08`.
- **Commit often**; back up raw logs outside the repo (disk is tight: 19 GB free).
- **Log AI usage** briefly in `08` (what was AI-generated, how verified); useful for the report's methodology and for academic-integrity transparency.

## Cut list (if time runs short, in order)

Optional tasks (T3.8, T5.6, T9.7) → reduce pilot to 4 tasks → gate by replay only → drop repeats → drop `pr` surface (keep rule/comment/issue) → single model. **Never cut:** controls (A, B, D), detector validation, hand verification.
