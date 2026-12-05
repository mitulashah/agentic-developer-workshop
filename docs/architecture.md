# Know which part owns the decision

The workflow is small on purpose. It gives us a place to test the boundaries before adding more agents or integrations.

| Component | Responsibility | File |
|---|---|---|
| CLI | Validate inputs, select an explicit mode and fictional identity, display results and failures. | `src/workshop_lab/cli.py` |
| Cargo book | Validate typed contracts/nominations, enforce desk access and perform exact reconciliation. | `domain.py`, `data\trading_book.json` |
| Local UI | Streamlit renders comparisons, agent requests, scoped queues and explicit approval/recording actions. | `ui.py` |
| Knowledge | Match synthetic review policies and filter sources by the current principal. | `knowledge.py` |
| Agent Framework workflow | Run typed retrieval, reconciliation, LLM planning and validation executors. | `engine.py` |
| LLM planner | Call the explicit endpoint through Microsoft's `OpenAIChatCompletionClient`, native tools and the `Plan` schema. | `live.py` |
| Application validation | Check evidence, exact finding codes and whether the current policy permits a draft. | `engine.py` |
| Store | Persist the full assessed draft, review state, local exception cases and scoped conversation turns. | `store.py` |
| Telemetry | Export correlated application spans to local JSONL, without prompts, policy bodies or credentials. | `telemetry.py` |
| Evaluation | Exercise controls and emit the same result schema used in the Day 2 reporting task. | `evaluation.py` |

The typed path is `Request -> Grounding -> Grounding with Assessment -> Decision -> RunResult`. The planning executor calls a real Microsoft Agent Framework Agent against your configured LLM. Input/data failures stop or clarify before inference. This is not a hosted Agent Service deployment.

`ControlPlanner` is a deterministic test double used by the control evaluator and tests. There is no offline CLI agent mode. The pinned SDK's `OpenAIChatCompletionClient` speaks the common Chat Completions protocol; `OpenAIChatClient` is a different, Responses API client.

Quantities and tolerance percentages use `Decimal`, with no binary-float input or guessed density conversion. Both quantity tolerance and loading dates are inclusive. A unit mismatch prevents quantity comparison. Grade mismatch is flagged, not treated as an approved substitution. The output declares its check version and checked dimensions; terminal, pricing, credit, sanctions and demurrage are outside the initial checks.

## Tools are not authority

The native `get_nomination`, `get_contract` and `reconcile_cargo` functions capture the application principal and are limited to the requested cargo and linked deal. There is no model-supplied identity, role, quantity or loading-date argument. Tool results enter the evidence ledger and are checked again by the application. Reconciliation must actually be called before the model's plan is accepted.

There is no model-callable execute or approve tool. An agent can propose `answer`, `draft` or `clarify`; it cannot invent an action name. The application derives the full case from its own assessment, not model-authored parameters. A cited review policy must permit drafting and actual findings must exist. A clean result cannot become a manufactured exception.

An available citation is not proof that every sentence is faithful to it. Answer quality still needs evaluation and SME review.

## Approval binds to one draft

A draft includes its ID, owner, desk, session, summary, policy, full assessment and expiry. Its fingerprint covers all of those, including expected/observed values, units, evidence IDs and a hash of the source records/check version. Reads verify the payload. Approval requires the exact fingerprint, an unexpired draft and a different fictional approver with access to that desk.

Recording checks current requester/desk access, ownership, approval, expiry, current policy permission and source/check freshness. Case creation and the transition to `EXECUTED` happen in one SQLite transaction. A unique draft ID prevents duplicate recording. Same-ID retries recover an existing case, even after a lost response, later expiry or source change.

The comparison is against the loaded fixture snapshot at the start of the command. A real ETRM integration needs its own source version/ETag and concurrency contract; the local check is not a distributed transaction or a commercial approval.

These are application controls under a trusted local-file assumption. The fingerprint is not a digital signature. A person who can edit the SQLite database or change the source code can forge demo state. Replace this with an authenticated, authorized system of record before using real consequential actions.

## Context is scoped, not magic memory

History is keyed by principal and session. The planner receives at most the latest two conversation turns, with a one-hour retrieval lifetime. Old records are pruned on subsequent writes. The LLM receives bounded history as untrusted context; the deterministic test double does not infer follow-up intent.

This isn't durable cross-session memory, a semantic index or a deletion/compliance system. If you introduce any of those, specify ownership, isolation, retention and deletion behavior first.

## What the traces and checks mean

The local exporter records application span names, parent/trace IDs, timings, status and limited attributes. It does not configure a global exporter, send telemetry to Azure or collect model token usage. Trace write failures are surfaced rather than presented as a clean run.

The control evaluation checks cargo findings, exact quantity/date boundaries, unit/grade mismatches, missing contracts, proposals, denied writes, approval binding/expiry, source changes, retries, desk/session isolation, timeouts and invalid citations. Its latency measures local checks, not model inference.

The injected-instruction case proves that recording still needs approval. It does **not** establish general prompt-injection resistance. Endpoint integration tests exercise the real SDK's HTTP request format, tools and structured output using an in-process simulated transport—not a real cloud model.

For a real build, record model/deployment versions, inputs, expected behavior, observed answers and citations, tool results, usage, costs where available, and reviewed limitations.

## Keep production gaps visible

The starter has no real end-user authentication, delegated Entra flow, production authorization, ETRM/scheduling integration, production secret store, availability guarantees or model-quality certification. An LLM API key authenticates model access, not the fictional trader/reviewer. The CLI, `.env` and SQLite state are for a synthetic workshop, not an exposed production service.

Days 1-3 must finish the agreed learning slice and its checks. None of these gaps becomes solved merely by attending Day 4.
