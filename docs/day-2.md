# Day 2: use Copilot to make a small, verified change

Spend **270 working minutes** on Copilot development practice and **90 minutes**
starting the use-case build. Breaks/lunch don't count. Use an approved IDE, CLI
or app: inspect, agree a bounded plan, implement, run checks and review.
No exercise requires autonomous push, merge or repository-setting changes.

## Follow the schedule

| Time | Activity | Output |
|---|---|---|
| 9:00-9:15 | Kickoff | Checkout, Copilot access, pair roles and data/tool boundary. |
| 9:15-10:15 | Best practices | Bounded task, acceptance criteria, context and review plan. |
| 10:15-10:45 | Task brief and repo guidance | Comparison brief and exact verification commands. |
| 11:00-12:00 | Guided lab | Working per-case report comparison. |
| 1:00-2:30 | Paired lab | Policy gate, boundary checks and reviewed diff. |
| 2:45-3:00 | Review | Evidence of acceptance and preserved behavior. |
| 3:00-4:15 | Start the use case | One bounded position cause/constraint extension against a baseline. |
| 4:15-4:30 | Checkpoint | Current version, tests, dependencies and first Day 3 task. |

Breaks: 10:45-11:00 and 2:30-2:45. Lunch: 12:00-1:00.
The first six working blocks total 270 minutes; the final two total 90.

## Give Copilot enough context

Read `.github\copilot-instructions.md`. Ask Copilot to inspect `report.py`,
`test_report.py` and the relevant `acceptance.py` stage before proposing changes.
Use the [comparison brief](task-briefs.md#guided-lab-comparison), ask which
behavior/files/checks will change, and correct misunderstandings before editing.

Keep the test runner and final review under your control. Approve only the paths
and tools needed. Keep credentials, customer records and instructor solutions
out of context. The report exercises remain deliberately unfinished; don't solve
them by replacing fixtures or weakening acceptance.

## Guided lab, 60 minutes

`report.py` already summarizes a run; comparison is the feature you add.

```powershell
python -m unittest -v
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
python acceptance.py --stage compare
```

Both summary fixtures have three passing cases out of four and exit 1.
Comparison acceptance starts red. This is the exercise, not a broken installation.

The unchanged total hides a per-case change: `lookup` regresses while
`missing_source` is fixed. These are generic synthetic practice results, not
measurements of the position agent or a live model. In the use case, analogous
checks would concern grounded position evidence and a missing confirmation/feed.
Don't rename or rewrite the fixtures to fit the new domain.

Pacing:

1. 10 minutes: inspect inputs and define regression/fixed/unchanged/missing/added.
2. 10 minutes: review the plan and add focused tests.
3. 25 minutes: implement comparison, using failures to steer changes.
4. 15 minutes: run acceptance, preserve summary behavior and review the diff.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python acceptance.py --stage compare
```

Expected result:

```json
{
  "regressed": ["lookup"],
  "fixed": ["missing_source"],
  "unchanged": ["denied_write", "timeout_recovery"],
  "missing": [],
  "added": []
}
```

Exit 1 for a regression or missing baseline ID, 0 otherwise, 2 for invalid
input/arguments. JSON goes to stdout; errors go to stderr without success-shaped
output. A baseline failure that remains failed isn't a new regression.

## Paired lab, 90 minutes

Add the [policy gate](task-briefs.md#paired-lab-policy-gate). The driver works
with Copilot; the reviewer watches acceptance, data boundaries and the diff.
Swap halfway through.

```powershell
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
python report.py --compare fixtures\baseline.json fixtures\slow.json --policy policy.json
python acceptance.py --stage gate
```

PASS requires no regression, no missing baseline ID and every candidate latency
at or below the inclusive limit. Return all applicable sorted unique reasons:
`REGRESSION`, `MISSING_CASE`, `LATENCY_LIMIT`, alongside comparison fields and
`decision: "PASS"` or `"FAIL"`.

Spend 15 minutes on the brief, 45 implementing, 20 on boundary/failure cases and
10 reviewing. Test the exact threshold, one millisecond over, invalid policy
types and an added ID that doesn't hide a missing one.

This limited gate doesn't prove complete answer quality, safe trading or
production readiness. Preserve `policy.json`, fixtures and `acceptance.py`.

## Review the result

```powershell
python -m unittest -v
python acceptance.py --stage gate
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Check output shapes/exit codes and the diff, not just Copilot's summary. Confirm
no unrelated dependency, network call or instructor answer was added and the
application controls still pass.

## Start the use-case build, 90 minutes

Use Day 1's bounded new cause/constraint or validated synthetic firm-quote
comparison, following [the use-case brief](task-briefs.md#use-case-change).

```powershell
python -m workshop_lab evaluate --state-dir artifacts\day2 --out artifacts\day2\baseline.json
```

Start focused tests and a deterministic rule with explicit source versions,
freshness, MMBtu units and exact Decimal values. Reuse
`gather -> reconcile_position -> recommend -> prepare_action`, native
`read_position`/`reconcile_position`, structured `Plan.alternative_id`, immutable
payloads and the existing approval/gateway path.

Keep the core story intact: long 15,000 from 82,000 supply versus 67,000 demand;
delivery 67,000 plus storage nomination 15,000; 1,800 invented nomination/storage
cost versus 24,000 potential penalty. Submission doesn't move physical inventory
or eliminate commodity long. Missing/stale/contradictory evidence, insufficient
storage/capacity and a passed deadline block executable proposals.

Don't rebuild the framework, ask the model to calculate quantities, add a
reviewer-to-owner record step or implement sell-excess market execution.
Named trader **or** scheduler approval authorizes and submits in one action;
an authorized requester may approve their own proposal. Monitor remains
read/prepare only, with real model calls only for changed actionable evidence.

At 4:15, show the actual change/checks and save remaining work. Day 3 is required;
Day 4 isn't the recovery plan. If no genuine endpoint call is available, record
that dependency explicitly rather than presenting control tests as live inference.
