# Day 3: finish the path and prove what works

Today is required. Complete the bounded position cause/constraint extension,
the end-to-end human-authorized path, evaluation and handoff. Nothing required
should depend on optional Day 4. Don't expand this into autonomous trading.

## Follow the schedule

| Time | Activity | Required result |
|---|---|---|
| 9:00-9:15 | Confirm scope | One path, saved starting version and decisions on blockers. |
| 9:15-10:45 | Build | Core behavior, grounding and tool contracts work. |
| 11:00-12:00 | Connect the path | Real-LLM explanation, exact proposal, human approval/submission and a blocked path. |
| 1:00-1:45 | Baseline and evaluate | Expected/actual behavior, cases, results and traces saved. |
| 1:45-2:30 | Fix and retest | Priority failures corrected without losing controls. |
| 2:45-3:30 | Make checks repeatable | Same cases/commands rerunnable against revised version. |
| 3:30-4:00 | Demonstrate and review | Working path, failures and limitations reviewed. |
| 4:00-4:30 | Handoff | Configuration, checks, evidence, gaps and agreed ownership saved. |

Breaks: 10:45-11:00 and 2:30-2:45. Lunch: 12:00-1:00.

## Build one complete slice

Finish [the use-case brief](task-briefs.md#use-case-change). Add the agreed
versioned synthetic evidence and deterministic rule, then follow it through
native reconciliation, model recommendation, exact prepared payload and human
approval. Don't stop at an answer screenshot or a model saying "done."

The endpoint is real; the channel is local CLI/Streamlit; the downstream system
is a mocked local scheduling gateway. **Approve submission** revalidates latest
evidence, clock, capacity/storage and deadline, then atomically changes delivery
and storage nominations and persists a receipt. There's no separate reviewer
record step, trade, money movement or instant storage inventory update.

An authorized requester may approve their own agent-generated proposal. Named
human authorization is required, not a compulsory four-eyes policy. Persona
selection doesn't prove real authentication.

If endpoint access is blocked, agree/document the reduced verified slice and
unmet live-model acceptance. Don't claim the model was evaluated or defer required
verification silently. No genuine configured model call has yet been demonstrated.

## Check behavior and controls

| Case | Inspect |
|---|---|
| `POS-GAS-1001` | Exact 15,000 long; demand-revision cause; delivery 67,000 + storage 15,000 option; both nominations in one payload. |
| Cost/exposure explanation | Invented 1,800 versus potential 24,000; no real rates, guaranteed savings, instant injection or erased commodity long. |
| `POS-GAS-1002` | Healthy; no manufactured actionable exception. |
| `POS-GAS-1003` | Missing confirmation blocks executable proposal. |
| `POS-GAS-1004` | Storage constraint blocks infeasible storage proposal. |
| `POS-GAS-2001` | North gas visible only to intended desk; no Gulf leakage. |
| Evidence problem | Stale/missing/contradictory evidence blocks action rather than being invented away. |
| Exact boundaries | Injection/route/headroom limits and deadline; sufficient capacity isn't permission after cutoff. |
| Native tools / plan | Actual `reconcile_position` tool call required; `alternative_id` cannot inject arbitrary executable quantities. |
| Human decision | Exact fingerprint; trader OR scheduler may approve; analyst/guest cannot. Agent cannot authorize. |
| Changed source/payload | Prior consent doesn't authorize new versions or different parameters. |
| Rejection / modification | Reject submits nothing; delivery 68,000 derives storage 14,000 and visible residual 1,000 within policy; fresh unapproved proposal supersedes old. |
| Atomic gateway | Delivery/storage/version/audit receipt commit together; no half-change. |
| Lost response | `approve --fault lost_response` commits then reports uncertainty; same-ID `execute` returns one receipt without a second update. Pending recovery requires the named approval actor. |
| Clock/restart | Persisted time advances; restart doesn't reset deadline; fresh isolated state starts a new demo. |
| Monitor replay | Fake JSON edits reread; unchanged polls don't repeatedly call real agent; monitor never approves/submits. |
| Principal/session context | History/evidence don't cross scope; untrusted instructions cannot bypass application controls. |

For sell-excess, verify it stays indicative without firm quote, credit and market
execution. A firm-quote extension may validate comparison eligibility, but this
lab still doesn't execute a sale. Leaving imbalance remains an out-of-scope risk
decision. No density conversion is invented.

## Save and compare evidence

```powershell
python -m pytest
python -m workshop_lab evaluate --state-dir artifacts\day3 --out artifacts\day3\candidate.json
python report.py --compare artifacts\day2\baseline.json artifacts\day3\candidate.json --policy policy.json
```

The final command depends on the participant's Day 2 implementation. If it
is unfinished, use tests plus an explicit per-case JSON review and record the
missing gate; don't claim it ran or ship instructor answers into the checkout.

The evaluator uses deterministic test doubles; control timing isn't model
latency and its results aren't live-model quality. SDK transport tests aren't a
genuine cloud inference call. Add the extension's cases and preserve baseline
IDs—added cases don't erase missing ones.

Run the **actual configured LLM** on the agreed cases and save observed tool calls,
model/deployment identity, input evidence versions, expected/actual explanation,
selected alternative, exact payload, timings and usage/cost where available.
Have an SME review usefulness, faithfulness and whether the answer confuses
nomination balancing with selling gas or physical injection. Mark unavailable
measurements unavailable; don't invent live performance or costs.

For a new cause/constraint, show it in native reconciliation and model explanation,
prove the immutable payload incorporates only feasible allowed changes, and
repeat stale-source/deadline/approval/recovery checks. For a quote comparison,
test freshness, exact quantity and credit eligibility and prove no sale is
executable.

## Fix the failures that matter

Prioritize incorrect action, leaked evidence, unsupported claims, stale consent,
partial/duplicated submissions and broken user flow. Change one relevant layer:
retrieval, rule, instructions, schema, context, tool contract or recovery.

Re-run affected cases, then existing controls. Review the actual diff/output/
trace, not just a green aggregate or a changed answer.

## Demonstrate and hand over

Show deterministic diagnosis, actual model-backed preparation, an exact named
human approval with mocked receipt, and a meaningful blocker. Demonstrate
rejection/modification or uncertainty recovery on separate appropriate drafts.
Use fresh isolated state where needed; restart isn't a deadline reset.

Save a [handoff](handoff-template.md) with version **0.4.0**, setup, public
synthetic inputs, clock/state directory, runnable commands, result files, traces,
actual model-call status and remaining production gaps. Assign owners/dates only
when agreed. Preserve old `supply-trading.sqlite`; current state is
`position.sqlite`.

The completion bar is a runnable slice, checked boundaries, evaluated behavior,
repeatable evidence and an accepted honest handoff—not production authorization.
