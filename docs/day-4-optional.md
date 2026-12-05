# Day 4 is optional

Don't use this day to rescue required implementation, permissions checks, evaluation or handoff. Those belong in Day 3.

If the required slice is complete, choose one extension that answers a real question. Keep the current baseline and compare the result before keeping the change.

| Extension | Try | Evidence to keep |
|---|---|---|
| Deeper evaluation | Add ambiguous, adversarial and multi-turn cases. Optionally integrate Microsoft's Azure AI Evaluation SDK for an approved live model. | Reviewed expected behavior, raw outputs, evaluator definitions and disagreements. |
| Better tracing | Add actual tool/model usage attributes or route approved telemetry to an OpenTelemetry collector. Keep sensitive content collection off. | Correlated traces, access/retention settings and proof that private content is not collected. |
| Repeatable automation | Extend CI's control/SDK checks with your completed gate or a scheduled approved LLM evaluation. | A real run, failure behavior and an owner for reviewing results. |
| Retrieval or context changes | Try a better matcher, source selection or context budget on a fixed case set. | Paired before/after results, latency and answer-quality trade-offs. |
| Orchestration | Introduce a second agent or workflow branch only if the single-agent path has a measured limitation. | Clear responsibilities, bounded calls and the same approval/identity controls. |
| Real integration planning | Map the synthetic identity/store to an approved channel and system of record. | Authorization design, test plan, owners and gaps; not a claim that the lab is production-ready. |

There are no hidden Day 4 dependencies. The LLM-backed cargo path, implemented terminal rule, basic model-quality review, controls and handoff belong in Days 1-3. Deeper evaluation, automation and extra integrations are optional.

Use current Microsoft documentation before adopting another capability:

- [Agent Framework workflows](https://learn.microsoft.com/agent-framework/workflows/)
- [Azure AI Evaluation SDK](https://learn.microsoft.com/python/api/overview/azure/ai-evaluation-readme?view=azure-python)
- [Agent Framework observability](https://learn.microsoft.com/agent-framework/agents/observability)
- [Azure Identity for Python](https://learn.microsoft.com/python/api/overview/azure/identity-readme)

Any live model, cloud resource or real downstream API needs its own approved access, data boundary and cost decision. Don't add credentials or production data to this public repository.
