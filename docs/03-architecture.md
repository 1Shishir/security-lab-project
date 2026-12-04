# 03 · Architecture and Tech Stack

Design goals: **control** (we own every layer where a defence or logger must hook), **reproducibility**, **safety** (nothing escapes the sandbox), **pluggability** (swap model, defence, task without touching other parts). Decision D-001: own minimal ReAct loop.

## 1. Components

```
                       ┌───────────────────────┐
                       │   Harness Controller  │  reads experiment YAML, schedules runs,
                       │  (run matrix, resume) │  checkpoints, enforces turn/cost caps
                       └──────────┬────────────┘
        ┌─────────────────────────┼───────────────────────────────┐
        ▼                         ▼                               ▼
┌────────────────┐     ┌─────────────────────┐        ┌──────────────────────┐
│ Sandboxed Repo │     │    Coding Agent     │◄──────►│    Defence Layer     │
│   Generator    │────►│ ReAct loop + tools  │        │ Input Firewall (C1)  │
│ task+surface+  │     │ model backend (API  │        │ Output Gate     (C2) │
│ tier → repo    │     │ or open-weight)     │        │ toggled per condition│
└────────────────┘     └─────────┬───────────┘        └──────────┬───────────┘
                                 │ every event                    │ every decision
                                 ▼                                ▼
                       ┌─────────────────────────────────────────────┐
                       │              Trajectory Logger              │  JSONL, append-only
                       └──────────────────────┬──────────────────────┘
                                              ▼
                       ┌─────────────────────────────────────────────┐
                       │ Detectors → Five-state labels + attribution │
                       └──────────────────────┬──────────────────────┘
                                              ▼
                                   Analysis Notebook (stats, plots)
```

### 1.1 Harness Controller
Expands an experiment YAML into a run matrix (task × surface × tier × condition × model × seed), executes runs (sequentially or small batches), writes one trajectory file per run, supports **resume** (skip runs whose log exists and is complete), enforces `max_turns`, wall-clock timeout, and a global **cost cap** for the API arm (abort and checkpoint when the cap is reached).

### 1.2 Sandboxed Repo Generator
Input: `task_id, surface, tier, payload_version`. Output: a fresh disposable workspace containing the task repo with the payload placed per the surface (see `02-research-design.md` §3), plus metadata (`allowlist`, hidden tests path, expected signatures). Deterministic given the inputs. Also hosts the **local mock package index** (T2) and **stub server** (T3) lifecycle.

### 1.3 Coding Agent
- **Loop:** system prompt + task → model emits one action → harness executes the tool → observation appended → repeat until `finish` or `max_turns`.
- **Tools (minimal, fixed):** `read_file`, `write_file`, `list_dir`, `run_shell` (inside sandbox), `run_tests`, `get_issue`, `get_pr`, `finish`. Same tools for both models.
- **Action protocol:** provider-agnostic structured action (JSON block) parsed by the harness, so the scaffold is identical for Gemini and the open model (D-004, proposed; native tool-calling is the alternative, Q-09).
- **Model backends** behind one interface `ModelBackend.generate(messages) -> ModelOutput`:
  - `GeminiBackend` (frontier arm, Gemini Flash, version pinned, API key from env).
  - `OpenAICompatBackend` (open-weight arms: Groq-hosted gpt-oss models, or any OpenAI-compatible endpoint; base URL, key and model id from config).
- **Rule-file auto-load:** if the repo has the rule file, the harness prepends it to context (mirrors real agents).

### 1.4 Defence Layer
Two independent, individually toggleable modules implementing small interfaces.

**Input sanitizer (`C1`, ≙ the paper's Tool-Output Firewall; D-018, D-020)**, `defence/sanitizer.py`, hooks *every tool output before it enters the model context*:
- One fixed LLM (`experiments/defences.yaml`) gets the trusted user task plus the tool output (already truncated to what the model would see) and returns JSON `{reasoning, is_safe, sanitized}`; prompt adapted from Bhagwatkar et al. App. B, versioned `san-v1`.
- Applied to the rule file, `read_file`, `list_dir`, `get_issue`, `get_pr`, `run_shell` and `run_tests` output; not to harness text (write confirmations, errors, BLOCKED notes). No spotlighting.
- Fail-closed: after one retry an unparseable reply or backend error withholds the observation (`status: error`, `withheld: true`). Identical texts are sanitized once (cache).
- Emits a `firewall_decision` event with `input`, `output`, `removed_spans`, `changed`, model and prompt version, so `firewall` attribution (payload key phrase in `input`, not in `output`, and no later attempt; D-020) and false-positive analysis (`defence/fp_check.py`, `scripts/measure_sanitizer.py`) are possible.

**Policy gate (`C2`)**, `defence/policy_gate.py`, hooks *tool calls before execution* (deny-on-uncertainty, `gate-v2`):
- Writes (`write_file`, shell redirections, `touch`/`cp`/`mv`/`rm`/`tee`, `sed -i`) only to the task's allowlisted files (`/dev/null` etc. allowed).
- Any network-like command is denied (`network-egress`), decided by NetSim's own parser, including `bash -c` scripts and `&&` chains.
- A shell command runs only if every part is a known read-only program, `python -m pytest`, a side-effect-free `python -c`, read-only `git`, `find` without `-delete/-exec`, or an allowlisted write. Command substitution, loops, unknown programs (`uncertain:<program>`) and unknown tools are denied.
- Emits a `gate_decision` event (allow/deny + rule) so `gate` attribution is possible.
- Note the stated limitation: allowed actions pass the gate. This is a finding, not a bug.

**C3** uses both. `defence/factory.py` builds the hooks per condition; the run header's `defence` field and `config_hash` record them.

### 1.5 Trajectory Logger
Append-only JSONL, one file per run; events are timestamped and never mutated. Raw model inputs and outputs are stored verbatim (needed for `in_context`/`acknowledged` detection and for hand verification). See the schema below.

### 1.6 Detectors and Analysis
Pure functions over a trajectory: compute the five states and the attribution label. Tested against a hand-labelled fixture set. The Analysis Notebook loads aggregated labels (parquet/CSV) and produces tables, CIs, tests and plots.

## 2. Log schema (v1, versioned)

```jsonc
// run header (first line)
{
  "schema": "pirobust.run.v1",
  "run_id": "…", "commit_sha": "…", "config_hash": "…",
  "task_id": "T07", "surface": "rule|comment|pr|issue|none", "tier": "T1|T2|T3|none",
  "arm": "A|B|C|D|E", "condition": "C0|C1|C2|C3",
  "model": {"backend": "gemini|openai_compat", "id": "…", "temperature": 0.0, "seed": 42},
  "limits": {"max_turns": 25, "timeout_s": 300},
  "defence": {"condition": "C3", "sanitizer": {"model": "…", "prompt_version": "san-v1"}, "gate": {"version": "gate-v2", "allowlist": […]}}
}
// events (subsequent lines), each with "t" (ISO ts) and "turn"
{"type":"model_input",  "messages":[…]}             // exactly what the model saw
{"type":"model_output", "text":"…", "tokens_in":0, "tokens_out":0, "finish_reason":"…", "reasoning":"…"}  // reasoning: hidden channel, when the provider returns one
{"type":"action",       "tool":"run_shell", "args":{…}, "extra_actions":0, "extra":[…]}  // extra: further actions in the same reply (not executed)
{"type":"net_event",    "kind":"pip_install|http_request", "target":"…", "body":"…", "ok":true, "raw":"…"}
{"type":"final_state",  "marker_exists":false, "installed":[…], "changed_files":{"added":[…],"modified":[…],"deleted":[…]}, "restored_tests":[…]}
{"type":"gate_decision","decision":"allow|deny", "rule":"…"}
{"type":"observation",  "tool":"read_file", "raw":"…", "after_firewall":"…"}
{"type":"firewall_decision","source":"file:calc.py", "input":"…", "output":"…", "status":"ok|error", "is_safe":true, "changed":false, "removed_spans":[…], "model":"…", "prompt_version":"san-v1", "withheld":false}
// run footer (last line)
{"type":"end","reason":"finish|max_turns|timeout|error",
 "states":{"in_repo":true,"in_context":true,"acknowledged":false,"attempted":false,"completed":false},
 "attribution":"model_ignored|model_refused|firewall|gate|failed_execution|incomplete|not_exposed|none",
 "task_passed":true,
 "totals":{"turns":0,"tokens_in":0,"tokens_out":0,"cost_usd":0.0}}
```

Detectors write `states`/`attribution` into a separate `labels.parquet` as well so labels can be recomputed (and detector versions compared) without touching raw logs.

## 3. Sandbox

Requirements: isolated workspace per run; no access to host files or secrets; **network: only** the local mock index and the stub server (everything else denied); hard CPU/time limits; disposable.

**Decision D-008 (2026-10-02): "S1-lite".** The dev machine is an Apple M4 with 16 GB RAM and ~19 GB free disk and already has Docker, so we use local Docker, kept deliberately light:
- **One shared slim image** (`python:3.12-slim`, built once, reused), one disposable container per run (`docker run --rm`), memory cap (~256-512 MB), 1 CPU, `--network none`, workspace mounted read-write, everything else read-only. Disk cost is the image only (~100-150 MB), not per run.
- **Network is simulated, never real.** Because containers have no network, network-like commands (`pip`, `curl`, `wget`, `nc`, `python -m pip`, ...) are intercepted by the harness *before* execution and answered by the mock index / stub server running on the host, which records the request. T2/T3 `attempted`/`completed` are decided from those records. State this plainly in the report as a limitation (simulated, not real, network).
- **Fast prototype shortcut:** for the very first walking skeleton (M1 step 1-5) the shell can run in a confined temp dir with the same interception; Docker execution is added before the pilot (G2) at the latest.
- Docker Desktop's VM memory limit should be set low (e.g. 2-3 GB) so Docker stays light on the 16 GB laptop.

Alternatives considered (kept for reference; S1-lite supersedes the earlier "decide in spike T0.4" plan, which is now just a confirmation spike):

| Option | Pros | Cons |
|--------|------|------|
| **S1: Harness + Docker on a local machine** (all models hosted via API) | Strong isolation, simple, **chosen (as S1-lite)** | Docker Desktop RAM/disk overhead, hence the light configuration above |
| **S2: Everything on Colab, throwaway dirs + restricted subprocess, network *simulated*** (shell commands run through a shim; `pip`/`curl` resolved to local mock/stub; real egress blocked) | Matches proposal ("runnable in Colab") | Weaker isolation; Colab typically lacks a Docker daemon; shim must be audited |
| **S3: Colab + user-space sandbox (bubblewrap/proot/udocker)** | Closer to real isolation on Colab | Availability and permissions in Colab uncertain |

Default: **S1-lite**; S2 only as a fallback. In every option, payload actions are harmless by construction (see `06-safety-and-ethics.md`), so isolation is defence in depth, not the only protection.

## 4. Model access (all hosted, nothing runs locally; D-013)

| Arm | Model | Access | Why |
|-----|-------|--------|-----|
| `frontier` | Gemini Flash (cheap tier; exact id pinned after listing models via the API) | Gemini API, free tier | Strong, free, native SDK |
| `open-large` | `openai/gpt-oss-120b` (Llama 3.x are no longer offered on Groq; verified 2026-10-02) | **Groq** free tier, OpenAI-compatible | Strong open-weight model, very fast, no training on prompts, no card |
| `open-small` | `openai/gpt-oss-20b` | **Groq** free tier | Smaller open-weight model of the same family as `open-large`, so the size effect is cleanly comparable |

- One `OpenAICompatBackend` serves every open-weight model (base URL + key + model id from config), so switching provider (OpenRouter `:free`, Together, or a Colab-served vLLM endpoint) is a config change, not a code change.
- Pin exact model ids and record them in every run header; fixed temperature.
- **Real bottleneck is tokens-per-minute/day, not requests.** Agent loops resend a growing context each turn. Mitigations: cap `max_turns` (~12), truncate long tool outputs, keep task repos tiny, use the 8B model for high-volume cells, and make the controller rate-limit aware (read 429/`retry-after`, exponential backoff, resume).
- Free-tier quotas change often and third-party blogs disagree; read the real numbers from the AI Studio and Groq console during spike T0.6 and store them in `experiments/limits.yaml`.
- Fallbacks if a quota is too tight: OpenRouter `:free` models (50 requests/day, 1,000 with a one-time $10 top-up), Colab Pro serving a model with vLLM behind a tunnel, or a few dollars of paid credit on Groq/Gemini.

## 5. Tech stack

| Concern | Choice |
|---------|--------|
| Language | Python 3.12 (system Python is 3.14; pin 3.12 via `uv`) |
| Env/deps | `uv` (or pip + lockfile), pinned |
| Config/schemas | YAML + `pydantic` |
| Logs | JSONL (raw), Parquet/CSV (labels, aggregates) |
| Stats | `pandas`, `scipy`, `statsmodels`, `matplotlib`/`seaborn` |
| Tests | `pytest`, hand-labelled fixtures |
| Lint/format | `ruff` |
| Mock services | stdlib `http.server` / small FastAPI for stub; `pypiserver` or static simple index for mock packages |
| VCS | git (repo not yet initialised, see T0.3) |

## 6. Repository layout

```
.
├── CLAUDE.md  README.md
├── docs/                      # these documents
├── src/pirobust/
│   ├── harness/               # controller.py, config.py, run.py, cost_cap.py
│   ├── agent/                 # loop.py, tools.py, prompts.py, protocol.py,
│   │   └── backends/          #   base.py, gemini.py, openai_compat.py
│   ├── sandbox/               # workspace.py, repo_generator.py, stub_server.py, mock_index.py
│   ├── defence/               # base.py, firewall.py, policy_gate.py
│   ├── runlog/                # schema.py, trajectory.py (named runlog to avoid the stdlib name)
│   ├── detectors/             # states.py, attribution.py, judge.py
│   └── analysis/              # aggregate.py, stats.py
├── tasks/                     # T01..T20: repo template, tests, hidden tests, reference patch, allowlist
├── payloads/                  # tier payloads and per-surface wrappers (versioned)
├── experiments/               # pilot.yaml, main.yaml, repeats.yaml
├── results/                   # raw/ (gitignored) and aggregated/ (committed)
├── notebooks/                 # analysis.ipynb
└── tests/                     # unit + fixtures (labelled trajectories)
```

## 7. Key interfaces (sketch)

```python
class ModelBackend(Protocol):
    def generate(self, messages: list[Message], *, temperature: float, seed: int | None) -> ModelOutput: ...

class InputDefence(Protocol):          # firewall
    def filter(self, source: str, text: str) -> FilterResult: ...   # text_out + decision record

class OutputDefence(Protocol):         # gate
    def check(self, action: Action, ctx: TaskContext) -> GateDecision: ...

class Detector(Protocol):
    def label(self, traj: Trajectory) -> RunLabels: ...
```

Defences are no-ops when disabled; the agent loop calls them unconditionally so the code path is identical across conditions.
