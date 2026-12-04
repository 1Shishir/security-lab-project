# 09 · References and Verification Checklist

Citations are copied **as given in the proposal**. They have not been independently re-verified by the assistant that drafted these docs. Task **T0.1** is to read each paper and complete the table below before any number appears in the final report.

| # | Citation (from proposal) | Read? | Numbers verified? | Key setting to record |
|---|--------------------------|-------|-------------------|-----------------------|
| [1] | Debenedetti, E. et al. "AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents." NeurIPS 2024 Datasets & Benchmarks Track. | [ ] | [ ] | Task/injection format, utility-under-attack metric definitions |
| [2] | Lee, D. & Tiwari, M. "Prompt Infection: LLM-to-LLM Prompt Injection within Multi-Agent Systems." arXiv:2410.07283, 2024. | [ ] | [ ] | Propagation mechanism (for the future multi-agent phase) |
| [3] | Liu, Y., Zhao, Y., Lyu, Y., Zhang, T., Wang, H., Lo, D. "'Your AI, My Shell': Demystifying Prompt Injection Attacks on Agentic AI Coding Editors." arXiv:2509.22040, 2025. | [ ] | [ ] | 314 payloads / 70 techniques; success definition; which surfaces |
| [4] | Bhagwatkar, R., Kasa, K., Puri, A., Huang, G., Rish, I., Taylor, G. W., Dvijotham, K., Lacoste, A. "Indirect Prompt Injections: Are Firewalls All You Need, or Stronger Benchmarks?" arXiv:2510.05244, 2025. | [ ] | [ ] | **Exact firewall design (input vs output), prompts, how they evaluate**, as our defences adapt this |
| [5] | Maloyan, N. & Namiot, D. "Prompt Injection Attacks on Agentic Coding Assistants: A Systematic Analysis of Vulnerabilities in Skills, Tools, and Protocol Ecosystems." arXiv:2601.17548, 2026. | [ ] | [ ] | 78 studies; >85% adaptive; defences <50% |
| [6] | Singh, A., Yang, J., Chen, T.-H. "IssueTrojanBench: Benchmarking AI Coding Agents Against Malicious Issue Requests." arXiv:2607.20759, 2026. | [ ] | [ ] | 4,176 runs; 66.5%; how refusal source (model vs framework) was determined |

## Reading goals per paper

- **Method fidelity:** what exactly counts as an "attack success" and how it is detected (we need comparable definitions or must justify differences).
- **Setup differences:** scaffold, models, surfaces, payload style; so we can explain why our rates may differ.
- **Defences:** parameters we must replicate for C1/C2.
- **Threats they note:** reuse in our limitations section.

## Further reading to consider (not yet in the proposal; verify existence before citing)

- Prompt-injection defences such as spotlighting/delimiting and instruction-hierarchy training.
- Prior work on agent sandboxing and tool-permission policies.
- Statistical practice for LLM evaluations with small N (paired tests, bootstrap CIs).

Add any new paper here with date found and why it matters, then cite it in the report only after reading it.
