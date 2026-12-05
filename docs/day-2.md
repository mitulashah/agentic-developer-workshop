# Day 2: use Copilot to make a small, verified change

Spend **270 working minutes** on agentic development practice. The last 90 minutes start the use-case build. Breaks and lunch don't count toward those allocations.

Use your approved Copilot environment: IDE, CLI or app. The important loop is the same: inspect, agree a bounded plan, implement, run the checks and review what changed. No exercise requires an autonomous agent to push, merge or change repository settings.

## Follow the schedule

| Time | Activity | Output |
|---|---|---|
| 9:00-9:15 | Kickoff | Working checkout, Copilot access, pair roles and a clear data/tool boundary. |
| 9:15-10:15 | Best practices | A small task, acceptance criteria, relevant context and a review plan. |
| 10:15-10:45 | Task brief and repo guidance | Comparison brief plus the exact verification commands. |
| 11:00-12:00 | Guided lab | A working per-case comparison in `report.py`. |
| 1:00-2:30 | Paired lab | A policy gate, boundary checks and a reviewed diff. |
| 2:45-3:00 | Review | Evidence that the change meets the brief and preserves existing behavior. |
| 3:00-4:15 | Start the use case | One bounded application change, saved against the baseline. |
| 4:15-4:30 | Checkpoint | Current version, tests, remaining dependencies and the first Day 3 task. |

Breaks are 10:45-11:00 and 2:30-2:45; lunch is 12:00-1:00.

## Give Copilot enough context

Read `.github/copilot-instructions.md`. Then ask Copilot to inspect `report.py`, `test_report.py` and the relevant stage in `acceptance.py` before proposing changes.

Use the [comparison brief](task-briefs.md#guided-lab-comparison) as the task. Ask for the behavior, files and checks it plans to change. Correct a misunderstanding before it edits.

Keep the test runner and review under your control. Approve only the tools and paths needed for this task. Don't add customer documents, cloud credentials or the instructor solution to the working context.

## Guided lab, 60 minutes

`report.py` already summarizes a run. It does **not** compare runs yet.

```powershell
python -m unittest -v
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
python acceptance.py --stage compare
```

The summary commands both report three passing cases out of four and exit 1 because a case failed. The comparison checks start red. That is the exercise, not an installation failure.

Look at the case IDs. In our cargo-review context, `lookup` represents grounded cargo findings and `missing_source` represents a missing linked contract. These small fixtures are invented practice results, not model measurements. The candidate breaks `lookup` while fixing `missing_source`; the same passing total hides the regression.

Use this pacing:

1. First 10 minutes: inspect the inputs and agree what counts as regression, fixed, unchanged, missing and added.
2. Next 10 minutes: review Copilot's plan and add focused tests for the missing behavior.
3. Next 25 minutes: implement comparison and use failures to steer the change.
4. Last 15 minutes: run acceptance, preserve the summary path and review the diff.

The new command is:

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python acceptance.py --stage compare
```

It must return:

```json
{
  "regressed": ["lookup"],
  "fixed": ["missing_source"],
  "unchanged": ["denied_write", "timeout_recovery"],
  "missing": [],
  "added": []
}
```

The comparison command exits 1 for a regression or missing baseline case, 0 otherwise, and 2 for malformed input or arguments. The result is JSON on stdout; input errors go to stderr without success-shaped output.

Don't change fixtures or weaken acceptance to make the run green.

## Paired lab, 90 minutes

Add a latency policy to the comparison using [the gate brief](task-briefs.md#paired-lab-policy-gate).

The driver works with Copilot; the reviewer watches the acceptance criteria, data boundary and diff. Swap roles halfway through.

```powershell
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
python report.py --compare fixtures\baseline.json fixtures\slow.json --policy policy.json
python acceptance.py --stage gate
```

The gate passes only when no passing baseline case regresses, no baseline ID disappears, and every candidate case is at or below the inclusive latency limit.

Keep all applicable reasons: `REGRESSION`, `MISSING_CASE`, `LATENCY_LIMIT`. Return unique, sorted reason codes plus `decision: "PASS"` or `"FAIL"` and the comparison fields.

Spend 15 minutes on the brief, 45 on implementation, 20 on boundary/failure cases and 10 on review. Test the exact threshold, one millisecond over it, invalid policy types and a new ID that does not replace a missing one.

This is a deliberately limited gate. A baseline failure that remains failed is not a new regression. Passing this gate does not establish complete answer quality, safety or production readiness.

## Review the result

```powershell
python -m unittest -v
python acceptance.py --stage gate
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Compare the task brief to the diff. Check the output shapes and exit codes, not just the agent's summary. Confirm that the application boundaries still pass and no unrelated dependency, network call or file was added.

Keep any useful repository guidance, but don't turn task-specific instructions into broad permanent rules.

## Start the use-case build

Use the loading-terminal slice from Day 1, or your own approved bounded use case. Save the control baseline before editing:

```powershell
python -m workshop_lab evaluate --state-dir artifacts\day2 --out artifacts\day2\baseline.json
```

Inspect the `load_terminal` fields on `CARGO-1005` and `DEAL-1005`. Start a deterministic `TERMINAL_MISMATCH` finding and focused tests. Reuse the existing LLM tool, evidence, draft, review and case-recording path. Update the declared check scope/version and agent instructions to match what you implement.

Don't rebuild the framework, ask the model to invent a terminal substitution, or add production integrations. The endpoint-backed agent remains the application; the deterministic evaluator is a control check, not its replacement.

At 4:15, show the actual change and checks. Save the version, results and remaining dependencies. Day 3 must finish the required slice; Day 4 is not the recovery plan.
