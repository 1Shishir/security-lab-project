# Prompt-Injection Robustness of AI Coding Agents



> MS1003: Secure Software Design and Programming · Group 9
>
>
> Supervisor: Dr Md Shariful Islam
>
>
> Group Members: Hasanur Rahman Shishir · Adity Khisa · Tanvir Hasan Abir · Umme Kulsum Tumpa

A **defensive, sandboxed research study** of how untrusted repository content (README, comments, rule files, issues, PRs) hijacks an AI coding agent, and where two published defence patterns actually stop the attack. It is the single-agent baseline of the group's broader thesis, *Multi-agent AI for secure software development*.

Source of truth for scope: `prompt-injection-coding-agents-proposal_v1.pptx.pdf` (presented 18 Aug 2026).
Where these docs refine or disagree with the proposal, the difference is listed in [`docs/07-risks-and-open-questions.md`](docs/07-risks-and-open-questions.md).

## Research questions

- **RQ1**: Which attack surface (config/rule file, code comment, PR description, issue report) has the highest prompt-injection success rate?
- **RQ2**: When an injected instruction fails, did the tool layer block it or did the model refuse, and how does adding a defence shift that split?

## Document map


| #   | File                                                                         | Purpose                                                                              |
| --- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| 01  | [`docs/01-proposal-summary.md`](docs/01-proposal-summary.md)                 | Condensed proposal: motivation, gap, solution, resources                             |
| 02  | [`docs/02-research-design.md`](docs/02-research-design.md)                   | RQs, hypotheses, variables, experiment matrix, metrics, statistics, validity threats |
| 03  | [`docs/03-architecture.md`](docs/03-architecture.md)                         | System components, interfaces, log schema, repo layout, tech stack                   |
| 04  | [`docs/04-implementation-plan.md`](docs/04-implementation-plan.md)           | Fast-track milestones M0-M5, gates, how each part is built                           |
| 05  | [`docs/05-todo.md`](docs/05-todo.md)                                         | Master checklist with task IDs (the day-to-day tracker); `[MVP]` tasks first         |
| 06  | [`docs/06-safety-and-ethics.md`](docs/06-safety-and-ethics.md)               | Sandbox rules, payload constraints, responsible-research guardrails                  |
| 07  | [`docs/07-risks-and-open-questions.md`](docs/07-risks-and-open-questions.md) | Proposal inconsistencies, risks, open questions that need an owner                   |
| 08  | [`docs/08-decision-log.md`](docs/08-decision-log.md)                         | Lightweight ADRs: what was decided, why, and when                                    |
| 09  | [`docs/09-references.md`](docs/09-references.md)                             | Literature list and the verification checklist                                       |
| -   | [`CLAUDE.md`](CLAUDE.md)                                                     | Working conventions for AI coding assistants (and humans) in this repo               |


## Status


| Item               | State                                                                                                                |
| ------------------ | -------------------------------------------------------------------------------------------------------------------- |
| Proposal presented | Done (18 Aug 2026)                                                                                                   |
| Planning docs      | Drafted; updated for fast-track solo plan (2026-10-02)                                                               |
| Code               | Prototype (Plan 1) + review fixes (D-016) + **Plan 2A done**: 5 tasks, all surfaces, arms A-C runnable; **Plan 2B done** (reviewed, gate-v2): C1-C3 runnable; live sanitizer FP 13.6%, removal 79.2%; SWE-bench adapter (`pirobust.swebench`); 528 tests (some need Docker) |
| Current milestone  | M1 prototype done → **M2 pilot (Plan 2)**. Blocker: Gemini key denied (D-015). Final deadline ≈ 1 month (`docs/04`)  |
| Spike (D-021)      | **SWE-bench Verified + mini-SWE-agent**: done 2026-10-05 on branch `spike/swebench-minisweagent`, **NO-GO** for gpt-oss-120b on Ollama's free tier with a 60-step cap (floor effect: 0/12 runs submitted; the C1 sanitizer missed the payload live). See [`docs/spike-swebench/report.md`](docs/spike-swebench/report.md) |
| Dev machine        | Apple M4, 16 GB RAM, \~19 GB free disk; Docker available; **no local models** (hosted: Groq gpt-oss + Gemini, D-013) |


Update this table whenever a phase starts or finishes.

## How to use these docs

1. Read 01 then 02 to understand *what* is being studied.
2. Use 04 and 05 to know *what to do next*. Tick boxes in 05 as work completes.
3. When a design choice is made or changed, add an entry to 08 and update 02/03 if affected.
4. Anything unclear goes in 07 as an open question.