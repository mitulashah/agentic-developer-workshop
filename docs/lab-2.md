# Lab 2: Copilot practice, then a research improvement

In this lab you use Copilot on two small practice exercises, then start the
research improvement you chose in Lab 1. Prerequisites: Lab 1, Copilot access,
dev dependencies installed and the [task briefs](task-briefs.md).

| Step | Activity | Output |
|---|---|---|
| 1 | Kickoff | Checkout, pair roles and scope. |
| 2 | Best practices | A small task with acceptance cases and a review plan. |
| 3 | Brief and repository guidance | A comparison plan and verification commands. |
| 4 | Guided comparison lab | A reviewed per-case comparison. |
| 5 | Paired policy-gate lab | All gate reasons and boundary cases checked. |
| 6 | Review | Summary behavior unchanged and diff reviewed. |
| 7 | Research build | One improvement measured against your Lab 1 baseline. |
| 8 | Checkpoint | Tests, dependencies and next step recorded. |

## 1. Give Copilot a focused task

**Objective:** give Copilot context and tests instead of asking for a whole solution.
**Prerequisites:** read `.github\copilot-instructions.md` and the
[comparison brief](task-briefs.md#guided-lab-comparison).

```powershell
Get-Content .github\copilot-instructions.md
Get-Content report.py
Get-Content test_report.py
python -m unittest -v
```

**Expected:** the existing summary tests pass.
**Exercise:** ask Copilot to read the comparison acceptance stage, list the
files, behaviors and tests it would change, and wait for your review before editing.
**Troubleshooting:** if Copilot proposes changing fixtures or `acceptance.py`,
reject it. Fix `report.py` instead.

## 2. Guided comparison lab

**Objective:** find per-case changes that matching pass totals hide.
**Prerequisites:** the [comparison brief](task-briefs.md#guided-lab-comparison).
Edit only `report.py` and `test_report.py`.

```powershell
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
python acceptance.py --stage compare
```

**Expected before you start:** both summaries report three of four passing and
exit 1. The comparison acceptance check fails until you complete the exercise.
**Exercise:** implement comparison by case ID as described in the brief. Add
tests for ordering, missing IDs and invalid input. Inspect, plan tests,
implement, then verify.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
```

**Expected when done:** `lookup` regresses, `missing_source` is fixed, and
`denied_write` and `timeout_recovery` are unchanged. The missing and added lists
are empty. The comparison exits 1 and the acceptance check passes.
**Troubleshooting:** a case that failed in both files is not a new regression.
Invalid arguments or input should exit 2 with a message on stderr.

## 3. Paired policy-gate lab

**Objective:** add a policy gate on top of the comparison.
**Prerequisites:** the comparison lab complete and the
[policy gate brief](task-briefs.md#paired-lab-policy-gate). Do not edit `policy.json`.

```powershell
python acceptance.py --stage gate
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
```

**Expected before you start:** the gate acceptance check fails.
**Exercise:** implement the policy validation from the brief and report every
reason that applies. Test latency 950 versus 949, rejection of Boolean values,
missing IDs, and an added case that must not hide a missing baseline case.

```powershell
python -m unittest -v
python acceptance.py --stage compare
python acceptance.py --stage gate
git --no-pager diff -- report.py test_report.py
```

**Expected when done:** both acceptance checks pass, and the good, candidate,
missing and slow fixtures produce the decisions listed in the brief.
**Troubleshooting:** if a check fails, fix `report.py`, not the fixtures, policy
or acceptance script.

## 4. Start the research improvement

**Objective:** use the same test-first approach on the research agent.
**Prerequisites:** your Lab 1 baseline and the improvement you chose from the
[research brief](task-briefs.md#research-change).

```powershell
python -m workshop_lab research status
python -m workshop_lab research evaluate --out artifacts\research\lab2-baseline.json
python -m pytest
```

**Expected:** status and evaluation results that match your Lab 1 baseline, and
passing tests.
**Exercise:** implement your improvement: PDF page citations, freshness or
period explanation, unit comparability or a fixed read-only query template.
Add a test for one failure case. Save a checkpoint using the
[handoff template](handoff-template.md).
**Troubleshooting:** keep the change small and read-only. If the model is not
configured, finish the local checks and continue in [Lab 3](lab-3.md).
