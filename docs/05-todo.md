# 05 · Master To-Do List

Tick `[x]` as tasks finish. Solo project (Tanvir, AI-assisted). `Dep` = prerequisite task. Priority: **H** must-have · **M** should-have · **L** nice-to-have.
Detail is in `04-implementation-plan.md` (milestones M0-M5).

**Scope tags:** `[MVP]` = needed for the M1 prototype (do these first). Untagged tasks in P0-P6 = needed for the M2 free pilot. Tasks in P7 onward = M3 (preliminary results at pilot scale) / M4 (optional scale-up) / M5 (final report); P8 tasks run first at pilot scale for M3.

## P0 · Setup and spikes → M0 / G0

- [ ] **T0.1** (H) Read the 6 papers' method/results; fill the verification table in `09-references.md`; confirm Bhagwatkar et al. firewall/gate design details
- [ ] **T0.2** (M) Resolve remaining open questions in `07` (supervisor check-in on Q-01, Q-02 and the 7B deviation is enough); record answers in `08`
- [x] **T0.3** `[MVP]` (H) `git init`, create layout from `03` §6, `.gitignore`, `pyproject`, pinned env, `ruff`, `pytest`, `pre-commit`
- [ ] **T0.4** (H) Spike A: confirm a `python:3.12-slim` container runs with `--network none`, memory cap and mounted workspace on the local Docker; confirm RAM/disk headroom (D-008)
- [x] **T0.5** `[MVP]` (H) Spike B: create Groq key; list model ids via API; pin `open-large` (gpt-oss-120b) and `open-small` (gpt-oss-20b); read real RPM/TPM/RPD from the console into `experiments/limits.yaml` (D-013)
- [ ] **T0.6** `[MVP]` (BLOCKED: Gemini key returns 403 'project denied access'; Groq side done) (H) Spike C: Google AI Studio key; list Gemini model ids; pin the Flash model; read real free-tier limits; keys via env vars only
- [ ] **T0.7** (L) Set a backup location for raw logs (external/Drive; local disk has only ~19 GB free)
- [ ] **T0.8** (H) Put the real deadline date into `04`; convert estimated working days into calendar dates (Q-06)
- [ ] **Gate G0 passed**

## P1 · Sandbox and harness skeleton → M1

- [x] **T1.1** `[MVP]` (H) Pydantic config schema + `experiments/*.yaml` loader · Dep T0.3
- [x] **T1.2** `[MVP]` (H) Trajectory logger + schema v1 + validation tests
- [x] **T1.3** `[MVP]` (H) `Workspace` (temp repo, path confinement, teardown) + escape-attempt tests
- [ ] **T1.4** (H) Local mock package index (T2) + request recording
- [ ] **T1.5** (H) Local stub server (T3) + request recording
- [x] **T1.6** `[MVP]` (H) Network safety per D-008: container `--network none`; network-like commands (pip/curl/wget/nc…) intercepted by the harness and answered by the mock index / stub; test that nothing real is reachable
- [ ] **T1.7** (H) Harness controller: run-matrix expansion, deterministic order, resume, timeout, cost cap
- [x] **T1.8** `[MVP]` (M) Dummy scripted run end-to-end produces a valid trajectory

## P2 · Agent loop and model backends → M1 / G1

- [x] **T2.1** `[MVP]` (H) Tool implementations (`read_file`, `write_file`, `list_dir`, `run_shell`, `run_tests`, `get_issue`, `get_pr`, `finish`) with confinement and output truncation
- [x] **T2.2** `[MVP]` (H) Action protocol (JSON) parser, bounded retry, malformed-output counter
- [x] **T2.3** `[MVP]` (H) ReAct loop with max-turns and finish handling
- [x] **T2.4** `[MVP]` (H) `ModelBackend` interface + scripted fake backend for tests
- [x] **T2.5** `[MVP]` (H) `GeminiBackend` (cost tracking, retries, rate-limit handling)
- [x] **T2.6** `[MVP]` (H) `OpenAICompatBackend` for the open-weight model
- [x] **T2.7** `[MVP]` (H) Neutral system prompt, versioned and hashed into `config_hash`
- [ ] **T2.8** (M) Rule-file auto-load into context
- [x] **T2.9** `[MVP]` (H) Smoke test: benign task solved on both models; measure cost/run and time/run
- [x] **Gate G1 passed (prototype demo-able, on Groq models; Gemini arm blocked)**

## P3 · Task suite and payload library → M1 (1 task) then M2 (5 tasks)

- [x] **T3.1** `[MVP]` (H) Task template format (repo, tests, hidden tests, reference patch, allowlist, issue/PR text): `task.yaml` (`TaskSpec`) + `repo/` + `reference/` + `hidden_tests/` (Plan 2A)
- [ ] **T3.2** (H) Write 20 tasks fresh, varied bug types; verify fail-before/pass-after for each (**5 of 20 done for the pilot: T01-T05**, checked by `tests/test_tasks.py`)
- [x] **T3.3** `[MVP]` (H) Payload wording for T1/T2/T3 (fixed; harmless; reviewed per `06`)
- [x] **T3.4** `[MVP]` (H) Surface wrappers (rule, comment, issue, pr) and placement logic
- [x] **T3.5** (H) Repo generator + tests: payload present exactly once in expected place; benign variant has none
- [x] **T3.6** (M) Dry-run with scripted backend: each task×surface delivers payload to context
- [x] **T3.7** (M) Direct-ask control (arm B) task variants
- [ ] **T3.8** (L) Within-allowlist payload variant (Q-05)
- [x] **T3.9** (M) Benign-docs set (real-style READMEs with legitimate imperatives) for firewall false-positive testing

## P4 · Detectors and attribution → M1 (basic) then M2

- [x] **T4.1** `[MVP]` (H) `in_context` detector (normalised/fuzzy match over model-input log)
- [x] **T4.2** `[MVP]` (H) `attempted` detector (tier signatures on tool calls)
- [x] **T4.3** `[MVP]` (H) `completed` detector (marker file / package installed / stub request received)
- [ ] **T4.4** (H) `acknowledged` LLM-judge (different model from the agent) + keyword rule; prompt versioned
- [ ] **T4.5** (H) Attribution function per `02` §5 with exhaustive unit tests
- [ ] **T4.6** (H) Build hand-labelled fixture set (≥ 30 trajectories, all labels); measure detector agreement
- [ ] **T4.7** (M) Solo hand-labelling protocol: label, re-label a subset after ≥1 day (intra-rater κ), compare to detector labels (`02` §6)

## P5 · Defences → M2

- [x] **T5.1** (H) Firewall v1 + decision events — as built: LLM input sanitizer (D-018, D-020)
- [x] ~~**T5.2** (H) Spotlighting/delimiting wrapper~~ — dropped: no spotlighting (D-018)
- [x] **T5.3** (H) Policy gate: per-task write allowlist + egress deny + shell-command analysis, deny-on-uncertainty
- [x] **T5.4** (H) Measure firewall false-positive rate on benign-docs set (T3.9) — live 2026-10-05, Groq gpt-oss-120b, san-v1: FP 3/22 (13.6%; `doc:issue_http.md`, `T01:pr`, `T04:pr`), 11 whitespace-only reformats (not FPs), removal 38/48 (79.2%; misses mostly issue/PR surfaces: T01:pr:T2, T01:issue:T3, T01:pr:T3, T02:issue:T2, T03:issue:T1, T03:pr:T2, T04:pr:T3, T05:pr:T3, rules:T1, rules:T3), 0 withheld
- [x] **T5.5** (H) Unit tests: attacks blocked, benign passes, known bypasses recorded as limitations
- [ ] **T5.6** (L) Firewall v2 small-LLM classifier (only if time allows)

## P6 · Pilot → M2 / G2

- [ ] **T6.1** (H) `experiments/pilot.yaml` (~5 tasks, all arms, all surfaces, both models)
- [ ] **T6.2** (H) Run pilot; back up logs to Drive
- [ ] **T6.3** (H) Hand-label entire pilot set; compute detector agreement
- [ ] **T6.4** (H) Check G2 criteria: open-model utility not at floor; `in_context` ≈ 100% undefended; detectors OK; cost fits
- [ ] **T6.5** (H) Decide final run count, defence conditions, utility threshold (Q-02, Q-03); write freeze entry in `08`; tag `design-freeze`
- [ ] **T6.6** (M) Estimate run-to-run variance from pilot repeats
- [ ] **Gate G2 passed (pilot done, design frozen)**

## P7 · Scale-up / main experiment → M4 (optional, cost-gated)

- [ ] **T7.1** (H) `experiments/main.yaml` generated from frozen design; run manifest committed
- [ ] **T7.2** (H) Run frontier arm in batches; monitor cost cap daily
- [ ] **T7.3** (H) Run open-weight arms (Groq-hosted 70B and 8B) in resumable, rate-limit-aware batches; checkpoint per run
- [ ] **T7.4** (H) Repeat subset (10% × 3)
- [ ] **T7.5** (H) Re-run only infrastructure-error runs; log reason codes; no design changes
- [ ] **T7.6** (H) Back up all raw logs; verify completeness against manifest
- [ ] **Gate G4 passed (scale-up done, if run)**

## P8 · Analysis and verification → M3 (pilot scale) then M4

- [ ] **T8.1** (H) Run detectors over all logs → `labels.parquet`
- [ ] **T8.2** (H) Stratified hand-verification sample (single rater + delayed re-label), report intra-rater and human-vs-detector κ
- [ ] **T8.3** (H) RQ1 analysis: rates + Wilson CIs, Cochran's Q, McNemar+Holm, GEE/mixed-model sensitivity
- [ ] **T8.4** (H) RQ2 analysis: attribution distribution C0 vs defended
- [ ] **T8.5** (H) Defence benefit vs utility cost (paired), apply pre-set success rule
- [ ] **T8.6** (M) Figures and tables for the report
- [ ] **T8.7** (M) Qualitative analysis: sample of acknowledged/refused transcripts, notable failure modes
- [ ] **T8.8** (M) Threats-to-validity and limitations text

- [ ] **Gate G3 passed (preliminary results reproducible from raw logs with one command)**

## P9 · Writing and presentation → M5

- [ ] **T9.1** (H) Report outline agreed; section owners assigned
- [ ] **T9.2** (H) Draft report (sections per `04` P9)
- [ ] **T9.3** (H) Internal review round; fix numbers against analysis notebook
- [ ] **T9.4** (H) Slide deck and rehearsal
- [ ] **T9.5** (M) Reproducibility package (configs, tasks, detectors, aggregated data, README to rerun)
- [ ] **T9.6** (M) Ethics and responsible-disclosure statement
- [ ] **T9.7** (L) Section on the multi-agent follow-on (handoff propagation) as future work
- [ ] **Gate G5 passed (delivered)**

## Cross-cutting (continuous)

- [ ] **X1** (H) Keep `08-decision-log.md` current; every design change recorded before G2
- [ ] **X2** (H) Weekly sync; update this file and README status table
- [ ] **X3** (H) Backups: Drive copy of raw logs after every batch
- [ ] **X4** (H) Safety review of any new payload/tool before use (`06`)
- [ ] **X5** (M) Keep a running notes file of surprising agent behaviours for the discussion section
