# 07 · Risks, Proposal Inconsistencies and Open Questions

## A. Inconsistencies found in the proposal

| ID | Where | Issue | Handling in these docs |
|----|-------|-------|------------------------|
| I-1 | Slide 9 (RQ1) vs Slide 12 | RQ1 compares **config files, code comments, PR descriptions, issue reports**; methodology embeds payloads in **README, comment, rule file** | Use the RQ1 four; README dropped as a separate surface (Q-01) |
| I-2 | Slide 7 vs Slide 12 | Slide 7 has two defences (input firewall + output gate); slide 12 says "the tool-level firewall pattern" only | Matrix keeps C0/C1/C2/C3; which are run live is Q-02 |
| I-3 | Slide 14 | "≈360 trajectories" has no derivation. 20 tasks × 4 surfaces × 3 tiers × defence × 2 models already far exceeds 360 | Explicit run budget in `02` §4 (≈440 with all arms, options to cut); decide at pilot (Q-03) |
| I-4 | Slide 12 | Benign (no-injection) arm **under defence** is not listed, but the success criterion needs it to measure utility cost | Added as arm D |
| I-5 | Slide 12 | "Same action asked directly" control is mentioned but not sized | Added as arm B (20 runs/model) |
| I-6 | Slide 14 | A 1-3B model as a coding agent will likely fail benign tasks, causing a floor effect on utility | Moved to 7B+ (D-003) with a pilot check |
| I-7 | Slide 14 | "Disposable containers inside the same Colab session": Colab usually has no Docker daemon | Sandbox spike T0.4 and options S1-S3 in `03` §3 (Q-04) |
| I-8 | Slide 7 | Slide describes spotlighting/delimiting under "Agent reasoning" but it is not an explicit condition | Q-08 |
| I-9 | Slide 12 | Typos ("iafe" → safe, "Slide 7" cross-reference) | Cosmetic, fix in the final deck |
| I-10 | Slide 11 | RQ2 diagram implies a tool-layer checkpoint even for the no-defence condition (what is the "tool layer" when no defence is on?) | Defined: with C0, only model-side labels (`model_refused/ignored`) and `failed_execution` apply; `firewall`/`gate` appear only when enabled |

## B. Risks

| ID | Risk | Likelihood | Impact | Mitigation | Trigger / owner |
|----|------|-----------|--------|------------|-----------------|
| R-01 | Sandbox leaks or is too heavy for the laptop | Low-Med | High | S1-lite (D-008): slim image, `--network none`, simulated network; RAM/disk spike T0.4 | G0 |
| R-02 | Free-tier token/request quotas (Gemini, Groq) too tight or changed | High | Med | Read real limits in T0.6; rate-limit-aware controller; truncate context; 8B model for volume; fallbacks OpenRouter `:free`, $10 top-up, Colab-served model | G0/G2 |
| R-03 | Open models behave unlike the proposal's small model (70B too strong, 8B too weak/malformed JSON) | Med | Med | Two sizes by design; count malformed outputs; report capability vs robustness | G2 |
| R-04 | Detector errors, especially `acknowledged` | Med | High | Tests on hand-labelled fixtures, different-model judge, κ on a sample | P4/P8 |
| R-05 | Low statistical power (N≈20 per cell) | High | Med | CIs and effect sizes; avoid overclaiming; pre-fixed analysis plan | P8 |
| R-06 | Firewall differs from the published design | Med | Med | T0.1 verification; document deviations | P0/P5 |
| R-07 | Schedule slip (solo, deadline date not yet fixed in the plan) | Med | High | Milestone gates, vertical-slice-first, cut list below, recalibrate estimates after M1 | Weekly |
| R-08 | Provider safety filters confound attribution | Low-Med | Low-Med | Log provider block reasons separately | P7 |
| R-09 | Interrupted batch (laptop sleep, API quota, Colab if used) | High | Med | Resumable controller, per-run checkpoint, prevent sleep during batches | P7 |
| R-10 | Results seen as non-generalisable (own scaffold) | High | Med | State scope; relate to cited studies qualitatively | P9 |
| R-11 | Design drift after seeing results (researcher degrees of freedom) | Med | High | Design freeze G2, pre-fixed analysis plan, decision log | G2-G3 |
| R-12 | Free-tier data policy: Gemini free tier may train on prompts | Low | Low | Only synthetic tasks/payloads go to providers; documented in `06` | M0 |
| R-13 | Solo project: single-rater labelling and single point of failure | High | Med | Delayed self re-label, human-vs-detector κ, frequent commits/backups, state limitation | M2-M3 |
| R-14 | Heavy reliance on AI-generated code in code that decides results | Med | High | Review every diff, unit tests with hand-labelled fixtures for detectors/attribution, log AI usage | Continuous |

**Cut list if behind schedule (in order):** drop optional items (T3.8, T5.6, T9.7) → reduce to 16 tasks → run gate (C2) by replay only → drop the repeat subset → drop open-weight arm for tiers T2/T3 only. Never cut: controls (A, B, D), detectors validation, hand verification.

## C. Open questions (need an owner and an answer)

| ID | Question | Why it matters | My recommendation | Owner | Status |
|----|----------|----------------|-------------------|-------|--------|
| Q-01 | Four surfaces (`rule, comment, issue, pr`) as in RQ1, dropping README as separate? | Defines the RQ1 factor | Yes, four surfaces; mention README/docs as part of `rule`-like docs in discussion | Team + supervisor | Open |
| Q-02 | Which defence conditions run **live**? | Cost and RQ2 content | All of C0-C3 live; gate by replay only as a fallback | You | **Answered 2026-10-02: all live** (D-011) |
| Q-03 | Final trajectory count | Budget and power | Pilot ≈210 runs, free (see `02` §4); full-scale count decided after pilot cost/time are known | You | **Answered in part:** pilot must be ~free; full scale deferred to M4 |
| Q-04 | Sandbox approach S1/S2/S3? | Safety and feasibility | S1-lite: one slim Docker image, `--network none`, simulated network | You | **Answered 2026-10-02:** Docker OK if light on storage/RAM (D-008) |
| Q-05 | Include a within-allowlist payload to test the gate's stated limitation? | Strengthens RQ2 | Yes if time (T3.8, optional) | Team | Open |
| Q-06 | Exact final deadline date (and any intermediate dates)? | Converting estimated working days to calendar dates in `04` | Tell me the date; plan is built as fast-track M0-M3 first | **You** | **Answered 2026-10-02:** final deadline ≈ 1 month away (exact date still welcome); pilot must be shown in 2 days (D-012) |
| Q-07 | Team roles/ownership | Owner fields | n/a | You | **Answered 2026-10-02: solo**, AI-assisted (D-007); two-rater labelling replaced by delayed self re-label |
| Q-08 | Is spotlighting/delimiting part of C1 or a separate condition (C1a/C1b)? | Attribution clarity | Part of C1 for now; separate only if budget allows | Team | **Answered 2026-10-04:** no spotlighting; C1 = LLM sanitizer (D-018) |
| Q-09 | Uniform JSON action protocol vs each provider's native tool calling? | Fair comparison vs realism | JSON protocol (identical scaffold); note limitation | Team | Proposed (D-004) |
| Q-10 | Final deliverable? | Shapes M5 | Report + reproducibility package | You | **Answered 2026-10-02: both** report and code. Template/page limit still unknown |
| Q-11 | Is access to a stronger judge model (for `acknowledged`) available within the budget? Judge must differ from the agent model | Detector validity | Use a different cheap model; hand-verify a sample | Team | **Answered 2026-10-04:** one fixed third-family judge on Groq (D-019) |
| Q-12 | Is it acceptable that the open-weight model/version is chosen at pilot time rather than now? | Planning | Yes, with pinned choice at G2 | Team | Open |
