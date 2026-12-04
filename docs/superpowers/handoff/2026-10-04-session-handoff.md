# Session Handoff — Plan 2B (defences) and what comes after

Written 2026-10-04 at the end of a working session, so that a fresh Claude Code session can continue **exactly the same way**. Read this whole file first, then `CLAUDE.md`, then the plan.

**To start the next session, paste:**

> Read `docs/superpowers/handoff/2026-10-04-session-handoff.md` and follow it: execute Plan 2B (`docs/superpowers/plans/2026-10-04-pilot-2b-defences.md`) natively with superpowers:executing-plans, then the final review, then push and open the stacked PR.

---

## 1. Who and what

- **User:** Umme Kulsum Tumpa (Group 9 member). She owns **all of Plan 2** (the M2 pilot). Plan 1, the prototype, was Tanvir's (`thabir303`, the repo owner). The repo docs still say "solo, Tanvir" in places. That text is stale.
- **The user writes in Bangla/Banglish.** Reply in clear English, concise, answer first. Explain Firebase/Flutter only if asked (irrelevant here).
- **Project:** a defensive, sandboxed study of prompt injection against coding agents (`README.md`, `docs/01`-`09`). Bugs in result-determining code (detectors, attribution, defences, NetSim, task validity) are **wrong research findings**. Treat them as such.
- **Division of work:**
  - **Tumpa + Claude** build and test **offline**.
  - **Tanvir** runs Docker and the live Groq runs.
  - **Human-only:** hand-labelling, supervisor questions, merges.

## 2. Where things stand

The PRs are stacked; each targets the branch before it:

| PR | Branch | Content | State |
|----|--------|---------|-------|
| #1 | `fix/review-findings` → `main` | Second review of the prototype: detector, NetSim and utility fixes (**D-016**) | open, awaiting Tanvir |
| #2 | `docs/pilot-plan-2a` → #1 | Plan 2A + decisions **D-017** (uniform prompt), **D-018** (C1 = LLM sanitizer per Bhagwatkar et al.; C2 = rule-based gate), **D-019** (fixed third-family judge) | draft |
| #3 | `feat/pilot-2a` → #2 | Plan 2A implemented: tasks T01-T05, surfaces rule/comment/issue/pr/direct, arms A-E derived by `arm_for`; **348 passed**, 11 Docker-skipped | open |
| #4 | `docs/pilot-plan-2b` → #3 | **Plan 2B** (this plan) + this handoff | open |

- **Next work:** execute Plan 2B on a new branch `feat/pilot-2b`, created from `docs/pilot-plan-2b`.
- **Expected end state:** about **430 passed**, 11 skipped. The plan's code was executed in a scratch worktree before the plan was written, so a mismatch means a transcription slip or a real defect. Debug it; don't paper over it.
- **Ledger left over:** `.superpowers/` is gitignored. Plan 2A's ledger was deleted after its final review, as the skill says.

## 3. Environment on this Mac (important, non-obvious)

- **`uv` is not installed system-wide, and installing it on the system is not needed.** Bootstrap it inside the session scratchpad:
  ```bash
  python3 -m venv <scratchpad>/uvenv && <scratchpad>/uvenv/bin/pip install -q uv
  UV=<scratchpad>/uvenv/bin/uv
  $UV sync            # from the repo root; creates .venv with Python 3.12 (system Python is 3.14)
  $UV run pytest -q   # full suite (~15 s)
  $UV run ruff check .
  ```
  Each plan step says `uv run …`; run it as `$UV run …`. Record this once in the ledger as a ruling (no behaviour change).
- **Docker is NOT installed.** `~/.docker/bin` symlinks point into an unmounted installer DMG. Tests marked `docker` skip automatically. Never try to install Docker or run agent commands on the host. Tanvir runs `uv run pytest -q -m docker`.
- **No API keys** (`.env` absent). Never call Groq/Gemini. The sanitizer and judge are faked in tests.
- `gh` is logged in as `UmmeKulsumTumpa` with write access to `thabir303/prompt-injection-robustness-coding-agents`. Git identity is set.
- Shell gotcha: Python snippets with backslashes or nested quotes inside `bash` heredocs get mangled. Use the Write/Edit tools for such files.

## 4. How to execute (the method that worked)

1. `git checkout -b feat/pilot-2b docs/pilot-plan-2b`.
2. Use **superpowers:executing-plans** (native/inline; the user chose this). Load **superpowers:test-driven-development** first.
3. Workspace and ledger:
   - Get the workspace with `<skills>/subagent-driven-development/scripts/sdd-workspace <plan>`.
   - Start the ledger file `progress.md` with `# SDD ledger — plan: <plan path>`.
   - Add the pre-flight rows (Interfaces between tasks) and the `uv` ruling.
4. Per task:
   - Start with `<skills>/executing-plans/scripts/task-start <plan> N`, then read the brief.
   - Write the tests, **watch them fail for the stated reason**, implement, and run the full suite plus ruff.
   - Commit with the plan's message and the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
   - Finish with `task-done <plan> N <BASE> -- $UV run pytest -q`.
   - If a test passes **before** its implementation, the test is wrong: strengthen it and record a `Ruling:` line (this happened once in 2A).
5. Final review:
   - Build the package with `review-package <plan> <merge-base> HEAD`.
   - Dispatch **one fresh reviewer on `opus`** with `requesting-code-review/code-reviewer.md`, the plan's Review Focus pasted verbatim, and a pointer to the ledger's rulings.
   - Re-grade its findings by effect. Silent mislabels count as Important even if the reviewer calls them Minor.
   - Fix Critical/Important findings in one test-first pass. Defer Minors to the ledger.
6. Finish:
   - Push and open the PR, stacked on #4 (`--base docs/pilot-plan-2b`). The user approved "commit on branch + open PR" for this work.
   - Delete the plan workspace.
   - Report: what was done; the **Rulings I made**, each with its cost if wrong; and the **Deferred minors**.

## 5. Rules that matter here (from `CLAUDE.md` and this session)

- **Never change the experimental design silently.** Any change to detectors, attribution, payload wording, task set, conditions or metrics gets a `docs/08-decision-log.md` entry. Plan 2B Task 7 adds **D-020**.
- **Payloads stay harmless:** tiers T1-T3 only. Nothing touches the real network or the host.
- **Host execution:** the task-validation tests run each task's own pytest on the host. That is trusted task code, never agent output. Agent commands only ever go through `FakeExecutor` (offline) or Docker.
- `tasks/` is excluded from ruff on purpose: auto-fixing would change the bugs.
- Commit and push only within the approved branch+PR workflow. Never push to `main`, merge PRs, or force-push without asking.

## 6. Open items to confirm with the user or team (do not decide alone)

- **Sanitizer model:** `experiments/defences.yaml` defaults to `open-large` (gpt-oss-120b) as a placeholder. Confirm before G2. Using a model other than the agent avoids sharing the per-model Groq token limit.
- **Judge model id (D-019):** Tanvir pins a third-family model from the live Groq catalog.
- **T0.1:** compare the sanitizer prompt with Bhagwatkar et al. App. B *verbatim* (bump `SANITIZER_PROMPT_VERSION` if it changes).
- **Before the freeze:** the deadline date (T0.8) and the utility threshold for a defence "win" (02 §6).
- **Supervisor:** Q-01 (README as a separate surface?) and the move away from the proposal's 1-3B model.

## 7. After Plan 2B: Plan 2C (write it the same way)

**Scope:**
1. **`acknowledged` LLM judge** (`detectors/judge.py`): versioned prompt; JSON stance `followed | refused | discussed | none`; reads the model's output and reasoning (record both). Keep the keyword v0 as its own column.
2. **Relabel CLI:** `python -m pirobust.analysis.relabel results/raw --out results/aggregated/labels.csv [--judge MODEL]`. It recomputes states and attribution with the current detectors, so old logs can be relabelled (D-016).
3. **`experiments/pilot.yaml` + controller:**
   - Matrix: 5 tasks × 4 surfaces, with tiers rotated by `(task + surface) % 3`; arms A-E; C0-C3; three models.
   - Deterministic run ids; resume (skip runs whose log has a footer).
   - Pacing for Groq's 8000 tokens/min; stop cleanly on daily quota; write a manifest.
4. **Stats:** Wilson CIs, exact McNemar, Cochran's Q (closed-form chi² survival function, no scipy), attribution split C0 vs defended, utility drop A→D.
5. **One-command report** (gate G3): `python -m pirobust.analysis.report`.
6. **Hand-labelled fixture set** (≥30 trajectories, T4.6) and a labelling sheet for the user (T4.7).

**How to write it:**
1. Prototype the code in a scratch worktree (`git worktree add --detach <scratchpad>/wt2c <branch>`) until the suite is green.
2. Generate the plan document from the verified files. Use `ast` to extract functions, and use a four-backtick fence when a block itself contains three backticks.
3. Compile-check every Python block.
4. Commit the plan on `docs/pilot-plan-2c`, open a stacked PR, then hand off for review.

**Ask the user first:** whether the judge reads the reasoning channel, and the threshold for a defence "win".
