# Know which part owns the decision

The workflow is small on purpose. It gives us a place to test the boundaries before adding more agents or integrations.

| Component | Responsibility | File |
|---|---|---|
| CLI | Validate inputs, select an explicit mode and fictional identity, display results and failures. | `src/workshop_lab/cli.py` |
| Knowledge | Match local synthetic policies and filter by the current principal before returning content. | `knowledge.py` |
| Agent Framework workflow | Run typed retrieval, planning and application-validation executors. | `engine.py` |
| Offline planner | Produce deterministic control responses. It does not infer meaning from chat history or call a model. | `engine.py` |
| Live planner | Use Foundry inference, a native function tool and the `Plan` schema. | `live.py` |
| Application validation | Accept only sources observed through authorized retrieval. Decide whether a cited policy permits a draft. | `engine.py` |
| Store | Persist immutable draft parameters, approval state, simulated tickets and scoped conversation turns. | `store.py` |
| Telemetry | Export correlated application spans to local JSONL, without prompts, policy bodies or credentials. | `telemetry.py` |
| Evaluation | Exercise controls and emit the same result schema used in the Day 2 reporting task. | `evaluation.py` |

The typed path is `Request -> Grounding -> Decision -> RunResult`. It is a real Microsoft Agent Framework graph in both modes. In live mode, the planning executor calls a Microsoft Agent Framework Agent. It isn't a hosted Agent Service deployment.

## Tools are not authority

The model-callable `search_knowledge` tool captures the current application principal. There is no model-supplied user or role argument. Its argument schema limits the query, and its results contain only policies that principal can read. Additional sources retrieved by the live tool enter the request's evidence ledger and are checked again by the application.

There is no model-callable execute or approve tool. An agent can propose `answer`, `draft` or `clarify`; it cannot invent a new action name. The application derives the draft summary from the actual user request, not hidden model parameters. A cited policy must permit drafting.

An available citation is not proof that every sentence is faithful to it. Answer quality still needs evaluation and SME review.

## Approval binds to one draft

A draft includes its ID, owner, session, summary, policy and expiry. A SHA-256 fingerprint covers those parameters. Reads verify that the payload still matches the fingerprint. Approval requires the exact fingerprint, a different fictional approver and an unexpired draft.

Execution checks the current requester role, ownership, approval and expiry. Ticket creation and the transition to `EXECUTED` happen in one SQLite transaction. A unique draft ID on tickets prevents duplicate execution; retries return the existing ticket, including after a lost response.

These are application controls under a trusted local-file assumption. The fingerprint is not a digital signature. A person who can edit the SQLite database or change the source code can forge demo state. Replace this with an authenticated, authorized system of record before using real consequential actions.

## Context is scoped, not magic memory

History is keyed by principal and session. The planner receives at most the latest two conversation turns, with a one-hour retrieval lifetime. Old records are pruned on subsequent writes. Offline mode does not use history to infer follow-up intent; live mode receives the bounded history as untrusted context.

This isn't durable cross-session memory, a semantic index or a deletion/compliance system. If you introduce any of those, specify ownership, isolation, retention and deletion behavior first.

## What the traces and checks mean

The local exporter records application span names, parent/trace IDs, timings, status and limited attributes. It does not configure a global exporter, send telemetry to Azure or collect model token usage. Trace write failures are surfaced rather than presented as a clean run.

The offline evaluation checks lookup, proposals, denied writes, approval binding/expiry, recovery, unavailable sources, identity/session isolation, timeout behavior, an injected-instruction boundary and invalid citations. Latency is measured for the local check, not for model inference.

The injected-instruction case proves that application execution still needs approval. It does **not** show that a live model resists all prompt injection. The live adapter tests use mocked transports.

For a real build, record model/deployment versions, inputs, expected behavior, observed answers and citations, tool results, usage, costs where available, and reviewed limitations.

## Keep production gaps visible

The starter has no real end-user authentication, delegated Entra flow, production authorization, remote ticketing integration, secret store, cloud deployment, availability guarantees or model-quality certification. The CLI and SQLite state are appropriate for a local synthetic workshop, not an exposed service.

Days 1-3 must finish the agreed learning slice and its checks. None of these gaps becomes solved merely by attending Day 4.
