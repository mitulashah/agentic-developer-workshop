# Lab 2: Copilot practice, then a research improvement

In this lab you use Copilot on two small practice exercises, then start the
research improvement you chose in Lab 1.

**Prerequisites:** Lab 1 and Copilot access.

## 1. Give Copilot a focused task

**Objective:** give Copilot context and tests instead of asking for a whole solution.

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

## 2. Compare two runs by case

**Objective:** find per-case changes that matching pass totals hide.
**Scope:** edit only `report.py` and `test_report.py`. Keep the existing summary
output. Do not add dependencies.

Input files contain exactly `{"cases": [...]}`. Each case has exactly three
fields: a unique, non-empty string `id`, a Boolean `passed`, and a non-negative
integer `latency_ms` (a Boolean `latency_ms` is invalid).

`--compare BASELINE CANDIDATE` prints one JSON object with these fields, each a
sorted list of IDs:

| Field | Meaning |
|---|---|
| `regressed` | Shared case passed in baseline, fails in candidate. |
| `fixed` | Shared case failed in baseline, passes in candidate. |
| `unchanged` | Shared case has the same pass/fail result. |
| `missing` | Baseline ID absent from candidate. |
| `added` | Candidate ID absent from baseline. |

Exit 1 if `regressed` or `missing` is non-empty, otherwise 0. Exit 2 for invalid
input or arguments, with the error on stderr and no JSON on stdout.

```powershell
python report.py fixtures\baseline.json
python report.py fixtures\candidate.json
python acceptance.py --stage compare
```

**Expected before you start:** both summaries report three of four passing and
exit 1. The comparison acceptance check fails.
**Exercise:** implement the comparison. Add tests for ordering, duplicate IDs,
malformed Booleans and missing IDs.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
```

**Expected when done:** `lookup` regresses, `missing_source` is fixed, and
`denied_write` and `timeout_recovery` are unchanged. The comparison exits 1 and
the acceptance check passes.
**Troubleshooting:** a case that failed in both files is not a new regression.

## 3. Add a policy gate

**Objective:** add a policy gate on top of the comparison.
**Scope:** `report.py` and `test_report.py`. Do not edit `policy.json`.

The policy file is exactly `{"max_latency_ms": <non-negative integer>}`.
Booleans, strings, negative values and extra fields are invalid, and `--policy`
without `--compare` is invalid. The output adds `decision` (`PASS` or `FAIL`)
and `reasons`, a sorted list of unique values from `REGRESSION`,
`MISSING_CASE` and `LATENCY_LIMIT`. The gate passes only when no
baseline-passing case regresses, no baseline ID is missing, and every candidate
latency is at or below the limit. Exit 0 for PASS, 1 for FAIL, 2 for invalid
input.

```powershell
python acceptance.py --stage gate
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
```

**Expected before you start:** the gate acceptance check fails.
**Exercise:** implement the gate and report every reason that applies. Test
latency 950 versus 949, rejection of Boolean values, missing IDs, and an added
case that must not hide a missing baseline case.

```powershell
python -m unittest -v
python acceptance.py --stage compare
python acceptance.py --stage gate
git --no-pager diff -- report.py test_report.py
```

**Expected when done:** both acceptance checks pass.
**Troubleshooting:** if a check fails, fix `report.py`, not the fixtures, policy
or acceptance script.

## 4. Start the research improvement

**Objective:** use the same test-first approach on the research agent.
**Prerequisites:** your Lab 1 baseline and chosen improvement.

The agent receives a question, calls read-only source tools and returns a
structured answer with citations:

```text
CLI / Streamlit / hosting adapter
  -> Microsoft Agent Framework agent + read-only function tools
  -> source registry
     -> PDF research | Snowflake | RightAngle | weather | financials | ERCOT
  -> evidence + tool activity
  -> structured answer + citations + limitations
  -> local run records, telemetry and evaluation
```

```powershell
python -m pytest
```

**Exercise:** implement your improvement with a test for one failure case. When
done:

1. Each evidence item still shows its source, provider, mode, ID, dates with
   timezone, units and citation.
2. An empty search result does not produce a made-up answer.
3. Source queries stay fixed and read-only, and a requested live source that is
   unavailable fails instead of returning simulated data.
4. PDF content keeps page citations, and quantities in different units are not
   converted or added together.

**Troubleshooting:** keep the change small and read-only. If the model is not
configured, finish the local checks and continue in [Lab 3](lab-3.md).
