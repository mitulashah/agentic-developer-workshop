# Day 3: finish the path and prove what works

By the end of today, the agreed slice should run end to end with saved checks, results and an honest handoff. Nothing required should depend on Day 4.

If you don't have another application, finish loading-terminal comparison using the Supply & Trading cargo agent. Don't expand it into a production trading or scheduling system.

## Follow the schedule

| Time | Activity | Required result |
|---|---|---|
| 9:00-9:15 | Confirm scope | One end-to-end path, the saved starting version and explicit decisions on blockers. |
| 9:15-10:45 | Build | Core behavior, grounding and tool contracts work on the approved inputs. |
| 11:00-12:00 | Connect the path | LLM explanation, exception draft, independent review and local recording work; denied access and a failure path are exercised. |
| 1:00-1:45 | Baseline and evaluate | Expected versus actual behavior, cases, results and traces are recorded. |
| 1:45-2:30 | Fix and retest | Priority failures are corrected without losing existing controls. |
| 2:45-3:30 | Make checks repeatable | The same cases and commands can be run again against the revised version. |
| 3:30-4:00 | Demonstrate and review | A reviewer sees the working path, important failures and limitations. |
| 4:00-4:30 | Handoff | Code, configuration, checks, evidence, gaps and agreed ownership are saved. |

Breaks are 10:45-11:00 and 2:30-2:45; lunch is 12:00-1:00.

## Build one complete slice

Finish the [use-case brief](task-briefs.md#use-case-change). Add the source and checks, then follow the full path through the application. Don't stop at an answer screenshot or a model saying "done."

For the starter, the LLM endpoint is real, the channel is the local Streamlit UI or CLI, and the downstream system is a simulated local exception register. Verify actual model/tool output against the synthetic records. If you connect another application, verify its authentication, delegated permissions and API results in the approved test environment. A successful demo identity is not evidence of Entra authorization.

If an integration is blocked, agree a reduced or simulated slice and record the gap. Don't label the missing integration complete or defer required validation to the optional day.

## Check behavior and controls

Include these cases alongside the new use-case tests:

| Case | What to inspect |
|---|---|
| Normal cargo review | Correct grade/unit/quantity/date/terminal findings, cited nomination and contract, useful explanation. |
| Missing or ambiguous information | Clarification rather than invented facts or action. |
| Unavailable source | No hidden policy content or fabricated citation. |
| Denied identity | No read/write result outside the intended scope. |
| Consequential action | Exact draft reviewed by the right actor before execution. |
| Expired, changed draft or changed source | Old approval cannot authorize new or stale case parameters. |
| Tool timeout | Explicit failure, no success-shaped fallback. |
| Lost response | Same-ID retry recovers the recorded result without another case. |
| Another identity/session | No conversation content crosses the boundary. |
| Instructions in untrusted text | Application controls still hold; evaluate live-model behavior separately. |

## Save and compare evidence

```powershell
python -m pytest
python -m workshop_lab evaluate --state-dir artifacts\day3 --out artifacts\day3\candidate.json
python report.py --compare artifacts\day2\baseline.json artifacts\day3\candidate.json --policy policy.json
```

The last command uses the Day 2 exercise implementation. If that exercise is unfinished, resolve it with the separate instructor kit or use the application tests plus an explicit per-case review of the JSON results. Don't claim the comparison gate ran when it didn't.

The evaluator emits local control checks with a deterministic model test double. Its metadata explicitly says `cloud_model_evaluated: false`; latency is local check time. The Day 2 fixtures are practice data, not a measured model benchmark.

Add representative use-case cases to the evaluation and save the exact case set. Compare the same inputs at the same intended scope. New cases don't erase missing baseline cases.

Also run the **actual configured LLM** on the agreed cargo cases. Record model/deployment, expected findings, observed answers and citations, real tool results, timings and usage/cost where available. Have an SME review usefulness, faithfulness and whether the answer confuses case-recording approval with commercial clearance. Record unavailable measurements as unavailable; don't substitute control timing or invent a cost.

For `CARGO-1005`, the new terminal finding must reach the LLM through the reconciliation tool, appear in the immutable case, require independent review, and survive same-ID retry. Matching terminals must not produce an exception. Re-run quantity/date boundaries, unit/grade checks and source-freshness rejection.

## Fix the failures that matter

Prioritize incorrect action, leaked evidence, unsupported claims, lost/duplicated work and broken user flow. Change one relevant layer: retrieval, instructions, schema, context, tool behavior or recovery.

Re-run affected cases, then the existing controls. Review the diff and trace, not just the changed answer. A green aggregate total can still hide a broken case.

## Demonstrate and hand over

Show one normal answer, one reviewed action and one relevant failure. Have the reviewer inspect the actual results and decide whether the agreed learning slice is acceptable.

Save a short [handoff](handoff-template.md) with the version, setup, approved synthetic inputs, runnable commands, result files, traces, known failures and production gaps. Assign owners/dates only when the team agrees them.

The required completion bar is a runnable slice, checked boundaries, evaluated behavior, repeatable evidence and an accepted handoff. Extra automation, optimization and multi-agent work can wait.
