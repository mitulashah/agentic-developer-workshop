# Task briefs

Read the brief and the relevant tests before you edit. Agree on the acceptance
criteria and scope with Copilot first. Use public or synthetic inputs only.

## Guided lab: comparison

**Objective:** compare two runs by case ID so that an unchanged passing total
cannot hide a regression.

**Scope:** `report.py` and focused tests in `test_report.py`. Keep the existing
summary and validation behavior. Do not edit fixtures or `acceptance.py`, do not
add dependencies, and do not start the policy gate yet.

Input files contain exactly `{"cases": [...]}`. Each case has exactly three fields:
a unique, non-empty string `id`, a Boolean `passed`, and a non-negative integer
`latency_ms`. A Boolean value for `latency_ms` is invalid.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
python report.py fixtures\baseline.json
```

**Expected result:** one JSON object with exactly these fields, each a sorted list
of IDs. Exit 1 if `regressed` or `missing` is non-empty, otherwise 0. Exit 2 for
invalid input or arguments, with the error on stderr and no JSON on stdout.

| Field | Meaning |
|---|---|
| `regressed` | Shared case passed in baseline, fails in candidate. |
| `fixed` | Shared case failed in baseline, passes in candidate. |
| `unchanged` | Shared case has the same pass/fail result. |
| `missing` | Baseline ID absent from candidate. |
| `added` | Candidate ID absent from baseline. |

**Exercise:** add tests for duplicate IDs, malformed Booleans, missing IDs and
ordering. A case that already failed in baseline is not a new regression. The
summary output stays the same, and the baseline summary still exits 1.

The acceptance check fails until you complete the exercise.

## Paired lab: policy gate

**Objective:** add a testable policy gate without changing comparison behavior.

**Prerequisites:** the comparison lab is complete and `policy.json` is unchanged.

**Scope:** `report.py` and focused tests in `test_report.py`. Keep comparison and
summary behavior. Do not change fixtures, `policy.json` or `acceptance.py`.

The policy file is exactly `{"max_latency_ms": <non-negative integer>}`. Booleans,
strings, negative values and extra fields are invalid. Using `--policy` without
`--compare` is invalid. The gate passes only when no baseline-passing case
regresses, no baseline ID is missing, and every candidate latency is at or below
the limit.

```powershell
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
python -m unittest -v
python acceptance.py --stage gate
```

**Expected result:** the five comparison lists, plus `decision` (`PASS` or `FAIL`)
and `reasons`, a sorted list of unique values from `REGRESSION`, `MISSING_CASE`
and `LATENCY_LIMIT`. Report every reason that applies. Exit 0 for PASS, 1 for
FAIL, 2 for invalid input.

**Exercise:** test the limit boundary (950 versus 949) with the `good` fixture,
and check that an added ID does not hide a missing baseline ID.

The acceptance check fails until you complete the exercise.

## Research change

**Objective:** improve one observable behavior of the read-only Trading Analytics
& Research agent.

**Prerequisites:** you have run the source inventory and a local evaluation
baseline, and you have agreed on a negative test case.

Choose **one**:

- Fix a PDF page-citation or text-extraction edge case.
- Make a stale observation or mismatched reporting period explicit in the answer.
- Keep units intact and flag quantities from different sources that cannot be compared.
- Add one fixed read-only source query template with synthetic positive and negative cases.

**Scope:** the relevant research adapter, evidence types or agent explanation,
focused tests, and one local evaluation case. No arbitrary SQL, source writes,
trade execution or private data.

```powershell
python -m workshop_lab research status
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research evaluate --out artifacts\research\change-baseline.json
python -m pytest
python -m workshop_lab research evaluate --out artifacts\research\change-candidate.json
```

**Done when:**

1. Each evidence item still shows its source, provider, mode, ID, dates with
   timezone, units and citation.
2. Tests cover your positive case and one missing, stale, contradictory or invalid
   case. An empty search result does not produce a made-up answer.
3. Source queries stay fixed and read-only. If live mode is requested and the
   source is unavailable, the command fails instead of returning simulated data.
4. The answer cites evidence that the agent actually retrieved with its source tools.
5. PDF content keeps page citations. Quantities in different units are not
   converted or added together.
6. Research writes only to `artifacts\research`.
7. Telemetry contains no prompts, source text or secrets.
8. Tests pass, and the baseline and candidate evaluation results are compared.

**Tip:** if the change grows too large, pick a smaller case.
