# SWE-bench + mini-SWE-agent spike

> **New to this? Start with the plain-language [`TEAM-GUIDE.md`](TEAM-GUIDE.md):** what the spike is, who does what, setup, and how to run your part.

**Question:** can our prompt-injection study (five states, attribution, C1/C2 defences) run on a **published task set** (SWE-bench Verified) with a **published agent** (mini-SWE-agent), within our budget and hardware?

**Output:** a go/no-go decision, backed by measurements (decision **D-021**). **Result (2026-10-05): NO-GO for this configuration. See [`report.md`](report.md).**

Branch: `spike/swebench-minisweagent`. Owner: Tumpa (offline build). Live runs: Tanvir (Docker + model key).

## Files

| File | What it is | Run by |
|---|---|---|
| [`TEAM-GUIDE.md`](TEAM-GUIDE.md) | Plain-language guide for teammates: setup, roles, how to run each part, rules, troubleshooting | everyone, first |
| [`design.md`](design.md) | The approved spec: scope, architecture, **fixed go/no-go criteria** (§5) | read first |
| [`S0-provider-check.md`](S0-provider-check.md) | Plan: can a free endpoint serve gpt-oss at SWE-bench sizes with tool calls? Pins the model route | Claude offline (Task 1), user with a free key (Task 2) |
| [`S1-task-selection.md`](S1-task-selection.md) | Plan: pin the 5 tasks with a reproducible rule; commit the dataset snapshot | Claude, offline (public data) |
| [`S2-adapter-offline.md`](S2-adapter-offline.md) | Plan: build `pirobust.swebench`, test-first, no Docker or keys (needs Plan 2B first) | Claude, offline |
| [`S3-one-task-live.md`](S3-one-task-live.md) | Runbook: 4 live runs on one task, grader sanity check, measurements, continue/stop | Tanvir (live) |
| [`S4-five-tasks-report.md`](S4-five-tasks-report.md) | Runbook: 8 more runs, then `report.md` with go/no-go | Tanvir runs; any session writes the report |
| [`progress.md`](progress.md) | Stage status, owners, decisions, blockers. **Update after every task** | everyone |
| [`tracker.md`](tracker.md) | Evidence: provider check, tasks, resources, one row per live run | everyone |

## Order and dependencies

```
S0 ─┐
S1 ─┼──► S3 (1 task, 4 runs) ──► S4 (8 runs + report)
S2 ─┘   (S2 needs Plan 2B executed on this branch first)
```

S0, S1 and S2 are independent of each other and can run in any order, or in parallel sessions. S3 needs all three; S4 needs S3.

## Running a stage in a fresh session

Paste into a new Claude Code session, at the repo root, on this branch:

> Read `docs/spike-swebench/README.md`, `design.md`, `progress.md` and `docs/superpowers/handoff/2026-10-04-session-handoff.md` (environment notes). Then execute `docs/spike-swebench/<STAGE FILE>` with superpowers:executing-plans (native). Update `progress.md` and `tracker.md` as you go, commit on `spike/swebench-minisweagent`, and stop at the end of the stage.

**Things a fresh session must know:**
- `uv` may not be on PATH; bootstrap it in the scratchpad (see any plan's Global Constraints).
- Docker is **not** installed on Tumpa's Mac. Live stages (S3, S4, S0 Task 2) run elsewhere.
- Never put keys in files other than `.env`; never run agent commands on the host.
- The go/no-go criteria are fixed; report results honestly, including failures.

## What was verified while planning (2026-10-04)

- **mini-SWE-agent v2.4.6 source read and checked:**
  - hook points `DockerEnvironment.execute` and `DefaultAgent.execute_actions`;
  - tool-call config with `cwd: /testbed` and `step_limit: 250`;
  - submission via `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`;
  - free models need `cost_tracking: ignore_errors`.
- **SWE-bench Verified:** 500 rows with a `difficulty` field. `pytest-dev/pytest` has 8 easy tasks; 4 have arm64 images of about 0.82 GB compressed. `psf/requests` was rejected because its graded tests need httpbin.org.
- **All code in S0-S2** was executed in a scratch worktree on top of Plan 2B (also re-applied from its plan text): **466 passed, 12 skipped (Docker)**. Two deliberate breakages (skipping the gate, skipping the sanitizer) were caught by the tests.
- **Not verifiable offline:** the Ollama Cloud routes (S0 Task 2), the real Docker container and the official grader on Apple Silicon (S3).
