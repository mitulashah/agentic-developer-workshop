# Task briefs: small changes with observable acceptance

Read the brief and relevant tests before editing; state acceptance criteria and
review scope with Copilot. Keep instructor answers out of the participant checkout.
Public/synthetic inputs only.

## Guided lab: comparison

**Objective:** compare runs by case ID so an unchanged passing total cannot hide a
regression. **Prerequisites:** `report.py` summary behavior and existing fixtures.
**Scope:** `report.py` and focused `test_report.py` tests only. Preserve summary and
validation; don't edit fixtures/acceptance, add dependencies or implement the gate
yet. This starter feature is unfinished.

Input files are exactly `{"cases": [...]}`. Each case has exactly a unique,
non-empty string `id`, Boolean `passed` and non-negative integer `latency_ms`;
Boolean latency is invalid.

```powershell
python report.py --compare fixtures\baseline.json fixtures\candidate.json
python -m unittest -v
python acceptance.py --stage compare
python report.py fixtures\baseline.json
```

**Expected after participant implementation:** one JSON object with exactly the
sorted ID lists below. Exit 1 if regressed/missing is non-empty, 0 otherwise, 2 for
invalid input/arguments. Errors go to stderr without success JSON.

| Field | Meaning |
|---|---|
| `regressed` | Shared case passed in baseline, fails in candidate. |
| `fixed` | Shared case failed in baseline, passes in candidate. |
| `unchanged` | Shared case has the same pass/fail result. |
| `missing` | Baseline ID absent from candidate. |
| `added` | Candidate ID absent from baseline. |

**Exercise:** test duplicate IDs, malformed Booleans, missing IDs and ordering.
A pre-existing failure is not a new regression. Summary remains unchanged and the
baseline summary exits 1.
**Troubleshooting:** comparison acceptance starts **red by design**. Generic
practice fixtures are not research-agent or live-model measurements; don't rewrite
them to fit the trading vocabulary.

## Paired lab: policy gate

**Objective:** add a testable gate without changing comparison semantics.
**Prerequisites:** comparison complete; original `policy.json`.
**Scope:** `report.py` and focused `test_report.py` tests. Preserve comparison and
summary; don't change fixtures/policy/acceptance or add cloud evaluation.

Policy is exactly `{"max_latency_ms": <non-negative integer>}`. Booleans, strings,
negative values and extra fields are invalid; policy without comparison is invalid.
PASS requires no baseline-pass regression, no disappearing baseline ID, and every
candidate latency at or below the limit.

```powershell
python report.py --compare fixtures\baseline.json fixtures\good.json --policy policy.json
python -m unittest -v
python acceptance.py --stage gate
```

**Expected after participant implementation:** five comparison lists, `decision`
(`PASS`/`FAIL`) and sorted unique `reasons`, collecting all applicable
`REGRESSION`, `MISSING_CASE`, `LATENCY_LIMIT`. Exit 0 PASS, 1 FAIL, 2 invalid input.
**Exercise:** check 950 versus 949 for `good`; an added ID must not hide a missing
baseline ID. Preserve all reasons and prior summary behavior.
**Troubleshooting:** this acceptance also starts **red**. A small report gate does
not establish complete answer quality or production readiness.

## Research change

**Objective:** improve one observable evidence-first behavior in the read-only
Trading Analytics & Research agent.
**Prerequisites:** Lab 1 source inventory and local baseline; an agreed negative
case and focused test plan.

Choose **one**:

- Correct a PDF page-citation/extraction edge case without claiming OCR.
- Make a stale observation or mismatched reporting period explicit.
- Preserve units and identify a non-comparable cross-source quantity.
- Add one fixed read-only source template with synthetic positive/negative cases.

**Scope:** relevant research adapter/typed evidence/agent explanation, focused
tests and one local evaluation case. No arbitrary SQL, source mutations, trading
execution, private data, production deployment or participant report solutions.
Legacy commands and controls remain unchanged.

```powershell
python -m workshop_lab research status
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research evaluate --out artifacts\research\change-baseline.json
python -m pytest
python -m workshop_lab research evaluate --out artifacts\research\change-candidate.json
```

**Accept when:**

1. Source/provider/mode, evidence ID, timezone-aware dates, units and citation
   remain inspectable; observations are not relabelled current on retrieval.
2. The selected positive case and a missing/stale/contradictory or invalid case
   are covered; empty retrieval does not become an invented factual answer.
3. Queries remain fixed-template and read-only, and requested live mode fails explicitly
   rather than substituting simulated evidence.
4. Actual agent source-tool activity and valid citations support the answer.
   Config/inference failure cannot become deterministic success.
5. PDF content stays page-cited and public; image-only text is not invented.
   No density conversion or cross-unit aggregation is fabricated.
6. Research writes only its local artifacts; legacy state and nomination
   authorization/submission controls are preserved.
7. Telemetry exports allowlisted metadata, not prompts, source text, secrets or
   raw exceptions. Focused tests, local evaluation and reviewed diff are recorded.
8. Real inference is separately observed or marked not run; no Azure deployment
   or live-source success is claimed from doubles/protocol smoke.

**Troubleshooting:** narrow an overlarge slice rather than add hidden fallbacks.
No Lab 4 cloud dependency may block the required lab. Use the emitted evaluation
schema, not assumed report-exercise compatibility.
