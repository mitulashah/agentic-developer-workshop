# Know which part owns the decision

The lab handles a physical natural-gas position before a nomination deadline.
It does not review cargo contract tolerances or record exception cases. The
consequential learning step is an exact, human-authorized change to **mocked
delivery and storage nominations**.

## The operational story

`POS-GAS-1001` is Gulf Coast gas for January 15, 2027. Its executed purchases and
available supply are 82,000 MMBtu. Plant demand was 82,000 and is now 67,000.
The delivery nomination still says 82,000; storage injection says zero.

```text
Commodity long against revised demand = 82,000 - 67,000 = 15,000 MMBtu
Proposed scheduled allocation          = 67,000 delivery + 15,000 storage
```

The legitimate forecast revision and outdated nomination are the exception's
cause, not automatically evidence corruption. Contradictory evidence means the
source records themselves cannot be reconciled reliably—for example, incompatible
versions or confirmed trade/supply quantities—not merely that the forecast changed.

The synthetic source feeds represent:

| Feed | What reconciliation needs |
|---|---|
| ETRM executed trades | Bought quantities, book/desk, gas day and explicit source versions. |
| Available supply | Confirmed physical availability to compare with executed trades. |
| Demand forecasts | Prior/revised demand, revision evidence and freshness. |
| Nominations | Current plant delivery and storage injection quantities and version. |
| Transport capacity/restrictions | Available routes, limits and any applicable restriction. |
| Storage | Current inventory, maximum inventory and injection constraint. |
| Counterparty confirmation | Whether the relevant supply/trades are confirmed. |
| Market/penalty assumptions | Indicative alternatives and invented comparison costs; not firm execution terms. |

Every operational record has explicit versions/freshness. All quantities are exact
decimal values in MMBtu. Python validates units and never invents a density
conversion. Missing, stale or contradictory required evidence prevents an
executable proposal; an LLM explanation cannot waive that block.

## Compare alternatives without confusing the exposures

The default storage option passes these invented checks:

- Inventory headroom: `80,000 - 40,000 = 40,000 MMBtu`.
- Requested injection: 15,000, within the 20,000 injection limit.
- Storage-route availability: 15,000; this exact boundary is inclusive.
- Proposed delivery: 67,000, within the 90,000 delivery maximum.
- Fresh-state time remaining: 45 minutes before 09:30 CT.

| Alternative | Comparison | Executable by this lab? |
|---|---|---|
| Revise delivery and nominate storage together | Delivery 82,000 -> 67,000; storage injection 0 -> 15,000. Estimated cost `15,000 × (0.08 + 0.04) = 1,800`. | Yes, only while all deterministic checks and named-human authorization hold. |
| Sell excess | An indicative economic comparison; no firm quote, credit check or market-execution connector. | No. |
| Leave imbalance | Potential penalty `15,000 × 1.60 = 24,000`; an explicit risk decision. | No, outside nomination-only scope. |

These numbers are invented assumptions, not rates, quotes, guaranteed savings or
a market recommendation. Explain both feasibility and uncertainty.

The submitted payload changes **two nominations atomically**. Lowering plant
delivery alone does not eliminate purchased gas. Storage inventory remains
40,000 at submission; 55,000 would be a projected inventory only if the nominated
injection later physically happens. The 15,000 remains net commodity inventory
exposure. Scheduled allocation, demand deviation and commodity exposure are
different measures and must be labelled separately.

## Framework, tools and application code

| Component | Responsibility |
|---|---|
| CLI (`cli.py`) | Validate commands, select a demo principal, show evidence/results/errors. |
| Position domain (`domain.py`, `models.py`) | Validate typed feeds, exact reconciliation, alternatives and constraints. |
| Knowledge (`knowledge.py`) | Scope synthetic policy/source retrieval to the principal. |
| Typed workflow (`engine.py`) | `gather -> reconcile_position -> recommend -> prepare_action`. |
| LLM integration (`live.py`) | Real Microsoft Agent Framework Agent, pinned v1 Chat Completions adapter, native tools and structured `Plan`. |
| Store/gateway boundary (`store.py`) | Immutable drafts, fingerprint-bound human decisions, persisted clock, atomic local nomination update and receipt. |
| Local UI (`ui.py`) | Render positions/evidence/alternatives/payloads and invoke the same backend approval/reject/modify controls. |
| Telemetry/evaluation | Local traces and repeatable controls, clearly separated from live-model quality. |

`read_position` and `reconcile_position` are native **read-only** tools. They
capture the application principal and requested position; retrieved text and
model arguments cannot choose another identity or expand desk scope. An actual
`reconcile_position` tool call is mandatory before accepting the plan.

The structured `Plan` includes `alternative_id`. The model explains/recommends
from reconciled evidence. Python selects the matching allowed alternative and
derives/revalidates the immutable exact nomination payload. The model cannot
supply arbitrary executable quantities, approvals or action names.

There is no model-callable authorize or submit tool. A request, model answer,
monitor event or tool result is not human consent. Valid citations also do not
prove every sentence is faithful; model usefulness and explanation quality still
need review.

The `position` CLI command is a deterministic diagnostic. `run` calls the real
LLM. `ControlPlanner` and simulated HTTP transports are test doubles, never an
offline participant-agent fallback. Missing configuration or inference failure
remains an explicit error. No genuine configured model call has yet been verified.

## One explicit approval action

1. The agent prepares a proposal; no nomination changes.
2. A named authorized trader or scheduler inspects the exact payload, evidence,
   alternative, fingerprint, versions and remaining time.
3. `approve` binds that human authorization to the exact fingerprint.
4. In the **same explicit approval action**, application code re-reads/revalidates
   latest source versions, clock, capacity, storage constraints and deadline.
5. Only then does the mocked local scheduling gateway atomically update delivery
   and storage nomination/version state and persist a durable audit receipt.

An authorized requester may approve their own agent-generated proposal. This is
a named-human boundary, not a mandatory four-eyes policy. There is no separate
reviewer persona or owner-only record step.

| Persona | Scope |
|---|---|
| `scheduler`, `trader` | Gulf gas read/request and authorize/submit through application controls. |
| `analyst` | Gulf gas read/request only; cannot authorize. |
| `other_desk` | North gas only; cannot access Gulf positions. |
| `guest` | No access. |

Persona selection is not authentication. An API key authenticates model access,
not the selected human. Fingerprints bind demo payloads but are not digital
signatures. A person who can edit Python, JSON or SQLite can forge local state.
These controls assume trusted local files, not a production security perimeter.

Source/version changes, stale evidence, passed deadlines or insufficient
capacity/storage block fresh submission even after authorization. Changes require
new reconciliation and a fresh approved payload, not silent adaptation.

`reject` records the exact-fingerprint decision and reason without submitting.
`modify` derives a new proposal in Python, supersedes the old one and carries
**no approval** forward. For the bounded default example, delivery 68,000 derives
storage 14,000: total scheduled allocation remains 82,000, while a 1,000 MMBtu
residual against revised plant demand remains visible and must be within policy.
Neither this residual nor nomination balancing means commodity long was sold.

## Durable submission and uncertainty

The gateway is local, not a real scheduling API. Both nomination changes, their
version update, the completed draft transition and audit receipt must commit
atomically. A unique draft identity prevents duplicate submission.

Ordinary `approve` both authorizes and submits. `execute` is for **already
authorized, pending work/recovery**, not a routine second step and not a bypass
for an unapproved draft. `approve --fault lost_response` authorizes and commits,
then reports a response lost after the mocked commit. Retry the **same draft ID**
with `execute` to recover its receipt; do not
create another proposal to compensate for an unknown response. A completed ID
returns its existing receipt rather than performing a new action, including
after later source changes or a passed deadline. Receipt recovery does not
authorize a fresh submission.

`execute` defaults to `scheduler`. Authorized-pending work must be resumed by
the same named approval actor; a completed receipt is recoverable by its visible
proposal owner or a desk authorizer. Pass `--user` explicitly. The execute fault
option is also available for already-authorized pending work.

A real scheduling integration would need its own concurrency, idempotency and
uncertain-outcome contract. The SQLite transaction proves only the local mock.

## Time, monitoring and state

A new state directory initializes January 14, 2027, 08:45
**America/Chicago** for the January 15 gas day. The persisted simulated clock
advances with elapsed wall time. Restart does not restore 45 minutes or reset
the 09:30 CT deadline. Fresh isolated `--state-dir` resets the demo clock.

`monitor --interval 10` polls fake JSON until Ctrl+C; `--cycles 2` bounds a demo.
With `--book <path>`, it rereads edited synthetic fixture records rather than
holding a startup snapshot. It invokes the real agent only for changed actionable
evidence, not every unchanged poll. Missing/stale/blocked input is surfaced, not
turned into an executable action. Monitoring never approves or submits.

`--book` is supported on `run`, `position`, `monitor`, `search`, `approve`,
`modify`, `execute` and `ui`. Use the same source book and state directory
throughout one proposal/approval/recovery path.

Version 0.4.0 stores position state in `position.sqlite`, preserving legacy
`supply-trading.sqlite` and `lab.sqlite`. UI and CLI share Python/SQLite state.
The UI is loopback-only; no hosting or visual redesign is part of this migration.

## What checks do—and do not—prove

Control evaluation should cover exact reconciliation, alternatives, missing
confirmation, freshness/contradictions, capacity, deadline, access, mandatory
reconcile calls, immutable payloads, approval/rejection/modification, atomic
submission and uncertain-response recovery. Test transports can exercise real
SDK request/tool/schema wiring without calling a cloud model.

Local control timing is not model latency. A prompt-injection control case is not
general injection-resistance certification. Record genuine model/deployment,
tool results, output, timings and reviewed limitations separately; do not invent
token usage, cost or a live-model success.

There is no real Endur/ETRM, pipeline, Teams, trade execution, money movement,
physical storage settlement, Entra end-user authentication, production secret
store, availability guarantee or model-quality certification. Days 1-3 complete
the learning slice, not those production gaps.
