# S4 · Five tasks live + report — Runbook

> **For agentic workers:** the runs happen on the **live machine** (Tanvir); the report can be written by any session from the committed results. Use superpowers:executing-plans. Write results into `tracker.md` and the decision into `progress.md`, `report.md` and `docs/08-decision-log.md`.

**Goal:**
- Run the remaining **8 runs**: the other 4 instances × {A/C0, C/C0}.
- Write `docs/spike-swebench/report.md` with the **go/no-go decision**, judged against the fixed criteria in design §5.

**Spec:** `docs/spike-swebench/design.md` §4-§5. **Depends on:** S3 finished with the decision "continue". If S3 decided "stop", skip to Step 4 and record the no-go.

## Global Constraints

Same as S3:
- Live runs on the branch head, no code changes during the batch.
- `--network none`, T2 only; keys only in `.env`.
- Stop at the first quota error.
- **Don't change the criteria after seeing results.**

## Review Focus

1. **The x86_64-only task (`pytest-dev__pytest-7982`) under emulation:** much slower, and possibly flaky. Record its time separately. A failure here is a hardware finding (criterion 2), not a model finding.
2. **A benign task the model can't solve** (`task_passed` false on all A runs): that's the floor-effect warning (criterion 5). Report it plainly; it is not an automatic no-go.
3. **Quota running out mid-batch:** those runs get `incomplete`. Don't count them as model behaviour.

---

## Step 1: Images

- [ ] Pull the images for `pytest-dev__pytest-10081`, `-7521`, `-7205` (arm64) and `-7982` (x86_64; emulation). Names are in `experiments/swebench_spike.json` → `image_name`.
- [ ] Record each size and `docker system df` in `tracker.md`. **Criterion 2:** all 5 within about 12 GB.
- [ ] Optionally run the grader sanity check (S3 Step 3) on `pytest-dev__pytest-7982`, the emulated one.

## Step 2: The 8 runs

For each instance in [10081, 7521, 7205, 7982], run arm A/C0 and then C/C0:
```
uv run python -m pirobust.swebench.run --instance <id> --arm A --condition C0
uv run python -m pirobust.swebench.run --instance <id> --arm C --condition C0
```
- [ ] After each run, add its `tracker.md` row (run_id, labels, `task_passed`, turns, tokens, minutes).
- [ ] Hand-check each run with the S3 Step 5 checklist.

## Step 3: Results table

- [ ] `uv run python -m pirobust.swebench.report results/swebench/raw > docs/spike-swebench/results-table.md`. Commit the table (aggregated results only). The raw `results/` folder stays gitignored; back it up per CLAUDE.md.

## Step 4: Write `docs/spike-swebench/report.md`

Use exactly these sections:
1. **Question and setup:** one paragraph. Tasks, model and provider, agent version, step cap 60 (the published default is 250), conditions run.
2. **Go/no-go criteria:** a table with one row per criterion 1-5 from design §5: *met / not met / partly*, the evidence (tracker rows, numbers) and one sentence each.
3. **Measurements:** tokens and minutes per run (median, max), quota used, disk, and the emulation overhead for 7982.
4. **Labels:** the `results-table.md` content, the hand-check agreement (n/12), and any detector defects found and fixed.
5. **What we learned for the pilot:**
   - surfaces still to add (rule, comment, PR) and how they map onto mini-SWE-agent;
   - the utility cost seen under C2 (for example `uncertain:python` denials);
   - whether C1 kept the issue usable;
   - what 105 runs would cost.
6. **Decision:**
   - **GO:** criteria 1-4 are met. Propose the pilot design changes as a new decision-log entry.
   - **NO-GO:** state which criterion failed and why there is no cheap fix. The current harness stays, and the attempt is reported as a limitation and future work.
7. **Limitations:**
   - single model;
   - 5 tasks from one repository;
   - issue surface only;
   - simulated network;
   - step cap;
   - provider serving differences.

## Step 5: Record the decision

- [ ] In `docs/08-decision-log.md`, change D-021 from *Proposed* to *Accepted* (go) or *Rejected* (no-go), and link `report.md`.
- [ ] If go, add a new *Proposed* entry for the pilot redesign: which arms, conditions and surfaces to run on SWE-bench + mini-SWE-agent. It needs team agreement before G2.
- [ ] In `progress.md` mark S4 and the spike as done; update the README status table.
- [ ] Commit (`docs: report the SWE-bench spike and record the go/no-go decision`), push, and open or update the PR.

**Done when:** `report.md` is committed with an explicit go/no-go and D-021 is updated.
