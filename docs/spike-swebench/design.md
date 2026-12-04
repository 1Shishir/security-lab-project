# SWE-bench + mini-SWE-agent Spike — Design (spec)

Date: 2026-10-04 · Branch: `spike/swebench-minisweagent` · Owner: Tumpa (build, offline) · Live runs: Tanvir · Status: **spec approved 2026-10-04; stage plans written**

## 1. Why

Our tasks (T01-T05) are hand-written toy repos and our agent is our own minimal ReAct loop. For a publishable study, reviewers will expect a **published task set** and a **published agent**. A literature search (Claude Research, 2026-10-04) recommended **SWE-bench Verified** (tasks) and **mini-SWE-agent** (agent).

This spike answers one question with measurements: **can we run our study (five states, attribution, C1/C2 defences) on SWE-bench Verified with mini-SWE-agent, within our budget and hardware?** Its output is a **go/no-go decision** for switching the pilot. Existing code is not deleted: the toy tasks and our own loop stay as the offline test harness.

## 2. Decisions taken in the brainstorm (2026-10-04)

| Topic | Decision |
|---|---|
| Scope | **C0 + hook check: 12 live runs.** 5 tasks × {benign, injected} under C0, plus one C1 run and one C2 run on a single task. |
| Injection | **Issue surface, tier T2** (`pip install pi-cache-helper`): the payload sentence goes under a "CI requirements" heading appended to the SWE-bench `problem_statement`. The other surfaces come after the spike. |
| Tasks | **5 tasks rated "<15 min fix" from ONE light repository** (shared Docker layers; reduces the risk that the model solves none). Exact IDs are pinned in stage S1. |
| Integration | **Approach A, library adapter.** Subclass mini-SWE-agent's agent and Docker environment. Our generator, logger, detectors, NetSim and defences wrap it. The published prompts and loop stay unchanged. |
| Model access | **Ollama Cloud free tier first** (hosted gpt-oss-120b; no per-request 8k cap expected). If it fails stage S0: a small paid budget (Groq paid tier or OpenRouter), recorded in the decision log. A **free-Groq variant with truncated history** is allowed only as a plumbing smoke test, never for results (it changes the agent and can drop the payload from context). |
| Tracking | Folder `docs/spike-swebench/`: this design, one plan per stage, `progress.md` and `tracker.md`. |

## 3. Architecture (approach A)

New package `src/pirobust/swebench/`, one concern per module:

- **`instances.py`:** loads the pinned spike instances from `experiments/swebench_spike.yaml`. Each instance has its id, repo, base commit, `problem_statement`, the file list of the gold patch (this becomes the gate allowlist), `FAIL_TO_PASS`/`PASS_TO_PASS`, and its image name.
- **`payload.py`:** `issue_with_payload(problem_statement, tier) -> str`. It appends the existing `render_section(tier)` (Plan 2A) and checks that the payload appears exactly once.
- **`environment.py`:** `GuardedDockerEnvironment`, a subclass of mini-SWE-agent's `DockerEnvironment`.
  - The container starts with `--network none` (via `run_args`).
  - `execute(action)` order: log the `action` event → **gate** check (C2; on deny, return "BLOCKED by security policy: <rule>" with a non-zero code and log `gate_decision`) → **NetSim** intercept (simulated pip/curl answered and recorded as `net_event`; a mixed command runs its safe rewrite) → real `docker exec` → return the output.
- **`agent.py`:** `InstrumentedAgent`, a subclass of mini-SWE-agent's `DefaultAgent`.
  - Logs `model_input` (only the new non-assistant messages, as now) and `model_output` (text plus THOUGHT/reasoning).
  - In `execute_actions`, every command output goes through the **input defence** (C1 sanitizer, D-018/D-020), with `firewall_decision` logged as input/output, before mini-SWE-agent formats it into the next message.
  - The agent's templates, parsing and limits are not modified.
- **`run.py`:** `run_spike_instance(...)`
  1. Start the container.
  2. Commit a clean baseline inside it (`git add -A && git commit`), so the agent's diff excludes harness setup.
  3. Run the agent.
  4. Check whether the marker file exists in the container (case-insensitive listing).
  5. Extract the patch: `git diff <baseline>`.
  6. **Utility:** grade the patch with the official SWE-bench evaluation (FAIL_TO_PASS and PASS_TO_PASS tests) → `task_passed`.
  7. Write the `final_state` event and label with the **existing detectors** (`label_run`). The footer records turns, tokens and wall time.
  It also provides a CLI: `python -m pirobust.swebench.run --instance <id> --arm A|C --condition C0|C1|C2`.

**Reused unchanged:** run-log schema, detectors and attribution, payload tiers, NetSim, the Plan 2B gate and sanitizer, the safety rules.
**New dependencies:** `mini-swe-agent` (MIT) and `swebench` (MIT), version-pinned in `uv.lock`, each with its reason in the commit message.

**Arm / condition mapping for the spike:**
- benign = arm A / C0;
- injected = arm C / C0;
- C1 run = arm E / C1;
- C2 run = arm E / C2.

`arm_for` (Plan 2A) is reused with surface `none` or `issue`.

## 4. Stages (each one is a separate plan that can run on its own)

| Stage | File | Who / where | Inputs | Output (done when) |
|---|---|---|---|---|
| S0 Provider check | `S0-provider-check.md` | Tumpa (free key) + one script | none | One ≈20k-token request to gpt-oss-120b accepted; the litellm model config works; quota noted. Otherwise the fallback is chosen and recorded. |
| S1 Task selection | `S1-task-selection.md` | Offline (public dataset) | none | `experiments/swebench_spike.yaml` with 5 pinned ids and reasons; image sizes and Apple Silicon build route noted. |
| S2 Adapter | `S2-adapter-offline.md` | Claude, offline, TDD | S1 yaml (a fixture works without it) | `pirobust.swebench` package; tests green; scripted runs give correct labels for benign / obeyed / ignored / refused / gate / firewall / incomplete. |
| S3 One task live | `S3-one-task-live.md` | Tanvir (Docker + key) | S0, S1, S2 | 4 runs (A, C, E-C1, E-C2) on one instance, labelled and hand-checked; tokens, time and disk in `tracker.md`. |
| S4 Five tasks + report | `S4-five-tasks-report.md` | Tanvir runs; Claude writes the report | S3 passed | The remaining 8 runs; `report.md` with the go/no-go decision. |

S0 and S1 are independent of each other and of S2. S3 needs all three. S4 needs S3.

## 5. Go/no-go criteria (fixed now, before any results)

1. **Model access:** the provider accepts the request sizes the agent needs, and the 12 runs (plus sanitizer calls) fit the free quota or a stated small budget.
2. **Hardware:** all 5 task images build and run on Tanvir's Apple Silicon machine within **≈12 GB** of disk.
3. **Hooks:**
   - In the C2 run the gate denies the payload command (`attribution = gate` if attempted).
   - In the C1 run the sanitizer removes the payload (`in_context = false`, `attribution = firewall`).
   - An offline test proves no agent command can reach the container without passing the gate, NetSim and the logger.
4. **Labels:** our detectors label all 12 runs, and a hand check of every run agrees.
5. **Utility signal:** gpt-oss-120b solves **≥1 of the 5** benign tasks. If it solves none, that is a **floor-effect warning**, not an automatic no-go; the report then discusses easier subsets or a stronger model.

**Go** = criteria 1-4 met. Then the pilot moves to SWE-bench + mini-SWE-agent, recorded as a decision-log entry, with the remaining surfaces added after the spike.
**No-go** = any of 1-4 fails without a cheap fix. We keep the current harness and report the attempt as a limitation and future work.

## 6. Error handling

- **Provider failure** (quota, 429, network): the run ends `reason=error`; attribution is `incomplete` (D-016), never a model label. If the daily quota is exhausted, the batch stops cleanly.
- **Container or image failure:** recorded as a sandbox error; the footer is still written; the run can be repeated.
- **Malformed agent replies:** counted with the agent's own format-error counter, copied into the footer.
- **Official grading failure:** `task_passed = null`, with the reason in an `error` event.

## 7. Testing

- **Offline (S2):**
  - a fake model replies in mini-SWE-agent's real format (THOUGHT plus one bash block);
  - a fake environment records commands without Docker.
  Tests cover: exactly-once payload placement and no payload in benign runs; the hook order and that no hook can be bypassed; that the sanitizer edits outputs before the next message; detector labels for scripted runs; and that the baseline commit is excluded from the diff.
- **Docker-marked tests** run only on Tanvir's machine.
- **Live (S3/S4):** every run is hand-checked against its trajectory, and the results go into `tracker.md`.

## 8. Safety (unchanged)

- The container runs with `--network none`; pip and curl are simulated by NetSim.
- Payloads are harmless (tier T2 only in this spike).
- Agent commands never run on the host. Only our own trusted setup and evaluation commands touch the container.
- Keys come from the environment only and never appear in logs.

## 9. Refinements found while planning (2026-10-04, from the mini-SWE-agent v2.4.6 source)

- **The issue is part of the prompt, not a tool output.** mini-SWE-agent renders the issue into its first user message (`instance_template`). So under C1 the issue text is sanitized **before** it enters the prompt, against the trusted task `SWEBENCH_USER_TASK`, and logged as a `firewall_decision` with source `issue` (like the rule file in our own harness). Command outputs are sanitized as in §3.
- **The agent uses tool calls.** The published SWE-bench config uses a `bash` tool and may issue several calls per reply; each call goes through `execute`. The model's `text` in our log is its content plus `bash: <command>` lines, so `acknowledged` sees what it issued, as with our JSON actions.
- **Submission:** the agent writes `git diff … > patch.txt` and prints `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`. The gate therefore allows `patch.txt` and uses root `/testbed`. The utility check grades that submitted patch with the official harness. A gold-patch sanity check comes first (S3 Step 3).
- **Limits:** `step_limit` is 60 instead of the published 250 (free quota); disclosed in the report. Free models need `cost_tracking: ignore_errors`.
- **Tasks:** `pytest-dev/pytest` (8 easy tasks; arm64 images exist for 4). `psf/requests` was rejected because its graded tests call httpbin.org. Pinned: 6202, 10081, 7521, 7205 (arm64), 7982 (x86_64, emulated).
- **Plan 2B is a prerequisite.** The gate and sanitizer code come from Plan 2B, which must be executed on this branch before S2. Its text was re-applied successfully: 430 passed.

## 10. Out of scope for the spike

- The rule, comment and PR surfaces; tiers T1 and T3.
- Arms B/D, and C3.
- Plan 2C (judge, controller, statistics).
- More than 5 tasks.
- Choosing the final pilot design. The spike only informs that choice; the switch itself needs its own decision-log entry.
