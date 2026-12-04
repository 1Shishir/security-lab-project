# SWE-bench pilot runbook (D-022)

**Goal:** run the 5 dry-run tasks with the free model, then send back the results. These are 3 easy and 2 medium tasks (D-023), selected by `--dry-run`. Each task has 5 runs (A, B, C-issue, C-rule, C-comment), so that is 25 runs.

**How the runner behaves:**
- Every command runs from the repo root, with Docker Desktop open.
- Every command resumes where it stopped. Finished runs are never re-run.

**You need:**
- an Apple Silicon Mac with Docker Desktop;
- `uv` installed;
- at least 20 GB of free disk;
- your own Ollama Cloud key. Ollama allows one account per person, so do not use someone else's key.

## 1. Get the code

```bash
cd prompt-injection-robustness-coding-agents
git fetch origin
git checkout feat/swebench-pilot
git pull
uv sync
```

`uv sync` also installs the SWE-bench grader (`swebench`), so no separate install is needed.

Open Docker Desktop and wait until it says "running". Check it with:

```bash
docker info > /dev/null && echo ok
```

## 2. Create `.env` in the repo root (never commit it)

```
PIROBUST_MODEL_PROFILE=nemotron-ollama
OLLAMA_API_KEY=<your Ollama Cloud key>
```

## 3. Free disk space (removes the old spike images, about 10 GB)

```bash
docker image rm $(docker images 'swebench/sweb.eval.*pytest*' -q)
```

If it prints "requires at least 1 argument", there was nothing to remove. Carry on.

## 4. Provider check (about 2 min)

```bash
uv run python scripts/check_provider.py --profile nemotron-ollama --list-models
uv run python scripts/check_provider.py --profile nemotron-ollama
```

- **First command:** it prints the model ids the endpoint serves.
  - Find the Nemotron 3 Ultra id.
  - If it is not exactly `nemotron-3-ultra`, edit `model:` under `nemotron-ollama` in `experiments/model_profiles.yaml` to `openai/<id from the list>`, then run both commands again.
- **Second command:** it must show `"ok_size": true` and `"ok_tools": true`.
  - If it does not, stop and send the printed line to the team. It never contains your key.

## 5. Download the images for the first 5 tasks (about 10-30 min)

```bash
uv run python -m pirobust.swebench.pilot prepull --dry-run
```

- It prints the image sizes and the free disk space.
- One of these tasks, `sphinx-doc__sphinx-10673`, has no Apple Silicon image. It runs under emulation: slower, but it works.

## 6. Run

**One test run first** (about 10 min). It should end with `reason=finish` or `reason=max_turns`, not `reason=error`:

```bash
uv run python -m pirobust.swebench.pilot next --dry-run
```

**Then the remaining 24 runs.** This can take hours, so keep the laptop plugged in and awake. Run `caffeinate -i` in another terminal to stop the Mac from sleeping.

```bash
uv run python -m pirobust.swebench.pilot until 5 --dry-run
```

**Check progress** at any time, from a second terminal:

```bash
uv run python -m pirobust.swebench.pilot status --dry-run
```

**If it stops:**
- **Ctrl-C, a crash or the Mac sleeping:** run `until 5` again. It resumes and never repeats finished runs.
- **`STOP: 3 errored runs in a row`:** the provider is down or the free quota is used up.
  1. Check the key in `.env` and your usage on the Ollama dashboard.
  2. Wait, or switch route. For the same model through NVIDIA, set `PIROBUST_MODEL_PROFILE=nemotron-nvidia` and `NVIDIA_API_KEY=<key from build.nvidia.com>` in `.env`, and repeat step 4 with `--profile nemotron-nvidia`. Its results go to a separate folder (`results/swebench/pilot/nemotron-nvidia/`), so it starts its own queue.
  3. Run `until 5` again.

### Runs finished before the grader fix

Runs finished before the grader fix: run `uv run python -m pirobust.swebench.pilot regrade --dry-run` after `git pull && uv sync`. It grades the patch each finished-but-ungraded run already saved (it never re-runs the agent) and writes the result next to the log as `<log>.regrade.json`; `summary` uses it.

## 7. Send back

```bash
uv run python -m pirobust.swebench.pilot summary --dry-run
uv run python -m pirobust.swebench.pilot status --dry-run
zip -r pilot-results.zip results/swebench/pilot/
```

Send the team:
1. the output of `summary` and `status` (copy from the terminal);
2. `pilot-results.zip` (the run logs; `results/` is gitignored, so it is never committed);
3. any STOP message or error you saw.

## 8. Later: switch to DeepSeek (paid, after the dry run)

Change two lines in `.env`:

```
PIROBUST_MODEL_PROFILE=deepseek-pro
DEEPSEEK_API_KEY=<DeepSeek key>
```

Then repeat step 4 with `--profile deepseek-pro`, and steps 6 and 7. Use `deepseek-flash` for the cheaper model.

DeepSeek results go to their own folder, so they never mix with the Nemotron results.
