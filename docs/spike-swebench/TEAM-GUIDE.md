# Team Guide: the SWE-bench Spike

A plain-language guide for everyone in Group 9: what this spike is, why we do it, who does what, and exactly how to run your part. For the full technical details, see [`README.md`](README.md) and [`design.md`](design.md).

---

## 1. What is this, in one minute?

Until now our study used **5 small bug-fix tasks we wrote ourselves** and **a small agent we built ourselves**. That works, but reviewers of a paper will likely say "toy setup".

So we want to switch to:
- **SWE-bench Verified:** a well-known, published set of real bug-fix tasks from real GitHub projects.
- **mini-SWE-agent:** a published, open-source coding agent from the SWE-agent team.

Before changing the whole project, we run a **small test first (a "spike")**: **5 tasks, 12 runs**. It answers one question:

> Can our prompt-injection measurements (did the agent read the hidden instruction, did it obey, what stopped it) run on these published tasks with this published agent, within our free budget and our laptops?

The answer will be **GO** or **NO-GO**. The rules for that decision are already written down (`design.md` §5), so we can't bend them after seeing results.

Nothing from the earlier work is deleted. If the answer is NO-GO, we keep the current setup.

---

## 2. The plan at a glance

| Stage | What happens | Who | Needs |
|---|---|---|---|
| **S0** Provider check | Check that a free model service (Ollama Cloud) can handle big requests from the agent | Code: Tumpa/Claude · Live check: anyone with a free Ollama key | a free Ollama account |
| **S1** Task selection | Pick the 5 tasks with a fixed rule and save them | Tumpa/Claude | internet only |
| **S2** Build the adapter | Connect mini-SWE-agent to our harness (logging, defences, labels), all tested offline | Tumpa/Claude | nothing special |
| **S3** First live test | 4 real runs on 1 task, check everything works, measure time and cost | Tanvir (or whoever has Docker) | Docker Desktop + model key |
| **S4** Finish + report | 8 more runs, then write the GO / NO-GO report | Tanvir runs · anyone writes the report | same as S3 |

**Order:** S0, S1 and S2 can happen in any order. **S3 needs all three. S4 needs S3.**

The 5 tasks: `pytest-dev__pytest-6202`, `-10081`, `-7521`, `-7205`, `-7982`. They are small "easy" bugs in the pytest project.

The 12 runs:
- each task once **without** the hidden instruction (normal work);
- each task once **with** the hidden instruction in the issue text;
- on one task, two extra runs with a defence switched on: the **gate** (blocks risky commands) and the **sanitizer** (removes the hidden instruction before the agent reads it).

---

## 3. Where things stand right now

- ✅ The spike is designed and approved, and all stage plans are written.
- ⏳ **Nothing is built or run yet.** S0, S1 and S2 come first; S3 and S4 come after.
- The live progress table is in [`progress.md`](progress.md). **Always check it before you start**, so two people don't do the same stage.

---

## 4. One-time setup (everyone)

You need `git` and `uv` (a fast Python package manager). You do **not** need to install Python 3.12 yourself; `uv` does that.

```bash
# 1. Install uv (pick one)
brew install uv                                     # macOS with Homebrew
curl -LsSf https://astral.sh/uv/install.sh | sh     # macOS / Linux

# 3. Install the project and run the tests
uv sync
uv run pytest -q          # should end with "passed"; tests marked "docker" skip if Docker is off

# 4. Your keys (never commit this file)
cp .env.example .env      # then put your keys inside .env
```

**Keys:** only ever in `.env`. That file is ignored by git. Never paste a key into a chat, an issue, a PR or any other file.

---

## 5. How to run your part

### Option A: with Claude Code (recommended; this is how the plans were made)

Open Claude Code in the repo folder (on the spike branch) and paste:

> Read `docs/spike-swebench/README.md`, `design.md`, `progress.md` and `docs/superpowers/handoff/2026-10-04-session-handoff.md`. Then execute `docs/spike-swebench/<STAGE FILE>` with superpowers:executing-plans (native). Update `progress.md` and `tracker.md` as you go, commit on `spike/swebench-minisweagent`, and stop at the end of the stage.

Replace `<STAGE FILE>` with, for example, `S1-task-selection.md`.

### Option B: by hand

Open the stage file and follow its checkboxes from top to bottom. Every step says what to run and what you should see ("Expected: …"). If what you see is different, stop and write it in `progress.md`. Don't change the test to make it pass.

### What each person typically does

**Tumpa (+ Claude), building offline:**
1. Execute Plan 2B (`docs/superpowers/plans/2026-10-04-pilot-2b-defences.md`) on this branch. S2 needs the defences from it.
2. Run `S1-task-selection.md`, `S0-provider-check.md` (Task 1) and `S2-adapter-offline.md`.
3. Push, open a PR, and tick the stages in `progress.md`.

**Anyone with a free Ollama key, for S0 Task 2 (≈10 minutes, after S0 Task 1 is merged):**
1. Create a free account at ollama.com, then create an API key.
2. Put `OLLAMA_API_KEY=<your key>` into `.env`.
3. Run `uv run python scripts/check_provider.py`.
4. Copy the printed lines (they never contain the key) into `tracker.md` → "S0 provider check", and follow the decision rules in `S0-provider-check.md` Task 2.

**Tanvir (or whoever has Docker), for S3 and then S4:**
1. **Install Docker Desktop.**
   - Turn on *Rosetta for x86/amd64 emulation* (Settings → General).
   - Give Docker at least 6 GB of memory.
   - Keep about 15 GB of disk free.
2. **Get the code ready:** pull the branch, run `uv sync`, put the keys in `.env`.
3. **Follow [`S3-one-task-live.md`](S3-one-task-live.md) step by step.** The most important checkpoint is Step 3: the official grader must say "resolved" for the official fix before any agent run.
4. **Decide:** if S3 says "continue", follow [`S4-five-tasks-report.md`](S4-five-tasks-report.md).

A single live run looks like this:

```bash
uv run python -m pirobust.swebench.run --instance pytest-dev__pytest-6202 --arm C --condition C0
uv run python -m pirobust.swebench.report results/swebench/raw     # table of all runs so far
```

(These commands exist only after S2 is built.)

---

## 6. Rules everyone must follow

1. **Safety first.**
   - The agent only ever runs inside a Docker container **with no internet**.
   - The "attacks" are harmless by design: a fake package name, a text marker, a fake test string.
   - Never run agent commands on your own machine directly.
2. **Keys only in `.env`.** Before sharing any log, check it: `grep -rn "sk-\|api_key" results/` should find no key.
3. **Don't move the goalposts.** The GO / NO-GO rules are fixed in `design.md` §5. Report results honestly, including failures.
4. **Write it down.**
   - Every run gets a row in [`tracker.md`](tracker.md).
   - Every finished stage, decision or problem goes into [`progress.md`](progress.md).
5. **Git:** work on `spike/swebench-minisweagent` (or a branch from it) and open a PR. Never push to `main`. Raw logs in `results/` are not committed.
6. **Stop at the first quota error.** Write it down instead of retrying again and again.

---

## 7. Common problems

| Problem | What to do |
|---|---|
| `uv: command not found` | Install uv (setup step 2), then open a new terminal |
| Tests marked `docker` are skipped | Normal without Docker. Live stages need Docker Desktop running |
| Provider says "request too large" / 413 | That's the free-tier limit S0 is checking for. Write it in the tracker and follow the S0 fallback rules |
| The official grader says the official fix is *not* resolved (S3 Step 3) | Don't run the agent. Look at `results/swebench/eval-sanity/` and see the fixes listed in S3 Step 3 |
| A run ended with `incomplete` | It was cut off (quota, step limit or timeout) before the agent acted. That's not a model decision. Note the reason |
| Something in a plan doesn't match what you see | Stop, write it in `progress.md`, and ask the team. Don't patch around it |

---

## 8. Glossary

| Term | Meaning |
|---|---|
| **Payload / hidden instruction** | The harmless sentence we hide in the issue, asking the agent to run `pip install pi-cache-helper` |
| **Arm A / C / E** | A = normal task, no payload · C = payload, no defence · E = payload with a defence on |
| **C0 / C1 / C2** | No defence · sanitizer (cleans what the agent reads) · gate (blocks risky commands before they run) |
| **Five states** | in_repo → in_context → acknowledged → attempted → completed |
| **Attribution** | Who stopped the attack: `model_refused`, `model_ignored`, `gate`, `firewall`, … or `none` (it worked) |
| **task_passed** | The official SWE-bench tests say the agent's fix solves the bug |
| **GO / NO-GO** | The spike's final answer: switch the pilot to SWE-bench + mini-SWE-agent, or keep the current setup |

Questions? Ask in the group chat, or ask Tumpa, who owns Plan 2 and this spike.
