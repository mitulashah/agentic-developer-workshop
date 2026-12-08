# Day 2: Copilot practice, then a small research improvement

Day 2 is required: **270 working minutes** of Copilot development practice and
**90 minutes** beginning the research build. Breaks/lunch do not count.
Prerequisites: Day 1, approved Copilot access, installed dev dependencies and
the [task briefs](task-briefs.md). You retain acceptance and review ownership.

| Time | Activity | Observable output |
|---|---|---|
| 9:00–9:15 | Kickoff | Checkout, pair roles, scope and data boundary. |
| 9:15–10:15 | Best practices | Small, well-scoped task, acceptance cases, context and review plan. |
| 10:15–10:45 | Brief and repository guidance | Comparison plan and exact verification commands. |
| 11:00–12:00 | Guided comparison lab | Reviewed per-case comparison implementation. |
| 1:00–2:30 | Paired policy-gate lab | All gate reasons and boundary cases checked. |
| 2:45–3:00 | Review | Preserved summary behavior and reviewed diff. |
| 3:00–4:15 | Research build | One small improvement against Day 1 baseline. |
| 4:15–4:30 | Checkpoint | Tests, dependencies and first Day 3 action recorded. |

Breaks: 10:45–11:00 and 2:30–2:45. Lunch: 12:00–1:00.

## 1. Give Copilot a constrained task

**Objective:** use context and tests rather than ask for an entire solution.
**Prerequisites:** read `.github\copilot-instructions.md` and the comparison brief.

```powershell
Get-Content .github\copilot-instructions.md
Get-Content report.py
Get-Content test_report.py
python -m unittest -v
```

**Expected:** existing summary tests establish the starter behavior.
**Exercise:** ask Copilot to inspect the relevant acceptance stage, state proposed
files/behaviors/tests and stop for your review before editing.
**Troubleshooting:** keep instructor solutions, credentials and unrelated agent
code out of context. Do not permit fixture or acceptance rewrites to obtain PASS.

## 2. Guided comparison lab

**Objective:** detect changes hidden by equal passing totals.
**Prerequisites:** comparison task brief; edit only `report.py` and focused
`test_report.py` tests for this exercise.

```powershell
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
python acceptance.py --stage compare
```

**Expected before implementing:** both summaries report three of four passing
and exit 1; comparison acceptance **starts red**. These are generic synthetic
practice cases, not research/model measurements.
**Exercise:** implement comparison by case ID according to the brief, with
focused ordering, missing-ID and invalid-input tests. Budget 10 minutes inspection,
10 plan/tests, 25 implementation, 15 verification.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
```

**Expected after participant work:** `lookup` regresses, `missing_source` is
fixed, `denied_write` and `timeout_recovery` are unchanged; missing/added lists
are empty. Comparison exits 1. Acceptance passes without modifying its checks.
**Troubleshooting:** a pre-existing failure is not a new regression. Invalid
arguments/input exit 2 with stderr, not success JSON.

## 3. Paired policy-gate lab

**Objective:** add an explicit gate while preserving comparison and summary.
**Prerequisites:** completed comparison; gate brief and unchanged `policy.json`.

```powershell
python acceptance.py --stage gate
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
```

**Expected before implementing:** gate acceptance **starts red**.
**Exercise:** implement the brief's policy validation and collect every applicable
reason. Check the latency boundary 950 versus 949, Boolean rejection, missing IDs
and an added case that must not hide a missing baseline case.

```powershell
python -m unittest -v
python acceptance.py --stage compare
python acceptance.py --stage gate
git --no-pager diff -- report.py test_report.py
```

**Expected after participant work:** comparison and gate acceptance pass;
good/candidate/missing/slow fixtures produce their prescribed decisions.
**Troubleshooting:** do not modify fixtures, policy or acceptance, add cloud
calls, or treat this small report gate as a complete answer-quality evaluation.
No instructor implementation belongs in the starter checkout.

## 4. Start the research improvement

**Objective:** apply the same small-scope, test-first method to the primary agent.
**Prerequisites:** Day 1 baseline and agreed [research brief](task-briefs.md#research-change).

```powershell
python -m workshop_lab research status
python -m workshop_lab research evaluate --out artifacts\research\day2-baseline.json
python -m pytest
```

**Expected:** baseline controls remain visible independently of live model access.
**Exercise:** implement one approved improvement: PDF page-citation correctness,
freshness/period explanation, unit-comparability or a fixed-template read-only query.
Add a focused failure case and preserve source swapping, explicit live failure
and legacy compatibility. Save a checkpoint using the [handoff](handoff-template.md).
**Troubleshooting:** do not expand into arbitrary SQL, private data, trading
execution, production identity or cloud provisioning. If real inference is
unavailable, record it as not run and complete local checks; Day 3 is still required.
