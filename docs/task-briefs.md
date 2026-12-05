# Keep the task small enough to verify

Use these as starting briefs for Copilot. Ask it to inspect the relevant files and explain its plan before editing. You still own the acceptance criteria and final review.

## Guided lab: comparison

**Outcome:** compare evaluation runs by case ID so an unchanged passing total cannot hide a regression.

**Scope:** `report.py`, focused tests in `test_report.py`. Preserve summary behavior and input validation. Do not edit fixtures or acceptance checks, add dependencies, change the agent application or implement the policy gate yet.

**Input:** two JSON files, each exactly `{"cases": [...]}`. Each case has exactly a unique non-empty string `id`, Boolean `passed`, and non-negative integer `latency_ms`. Boolean latency is invalid.

**Command:** `python report.py --compare <baseline> <candidate>`.

**Output:** one JSON object with exactly the following sorted ID lists:

| Field | Meaning |
|---|---|
| `regressed` | A shared case passed in baseline and fails in candidate. |
| `fixed` | A shared case failed in baseline and passes in candidate. |
| `unchanged` | A shared case has the same pass/fail result in both. |
| `missing` | A baseline ID does not appear in candidate. |
| `added` | A candidate ID does not appear in baseline. |

**Exit codes:** 1 if `regressed` or `missing` is non-empty; 0 otherwise; 2 for invalid input/arguments. No JSON success output on invalid input. A pre-existing failure is not a new regression.

**Evidence:**

```powershell
python -m unittest -v
python acceptance.py --stage compare
python report.py fixtures\baseline.json
```

The last command must preserve the existing summary and exit 1. Review duplicate IDs, malformed Booleans, missing cases and deterministic ordering.

## Paired lab: policy gate

**Outcome:** add an explicit, testable review gate without changing comparison semantics.

**Scope:** `report.py`, focused tests in `test_report.py`. Preserve the guided-lab feature. Do not change fixtures/acceptance, add cloud calls or replace the application evaluation.

**Command:** `python report.py --compare <baseline> <candidate> --policy <policy-file>`.

**Policy:** exactly `{"max_latency_ms": <non-negative integer>}`. Booleans, strings, negative values and unexpected fields are invalid. A policy without comparison is invalid.

**Gate:** PASS only if no baseline pass regresses, no baseline case is missing, and every candidate case has `latency_ms <= max_latency_ms`.

**Output:** the five comparison lists, `decision` (`PASS` or `FAIL`) and sorted, unique `reasons`. Collect all applicable reasons: `REGRESSION`, `MISSING_CASE`, `LATENCY_LIMIT`.

**Exit codes:** 0 for PASS, 1 for FAIL, 2 for invalid input/arguments. Comparison without policy and existing summary remain available.

**Evidence:**

```powershell
python -m unittest -v
python acceptance.py --stage gate
```

Check 950 versus 949 on the `good` fixture, which has a maximum latency of 950. Check that an added ID doesn't hide a missing baseline ID. Keep all failure reasons, not just the first.

This gate is not a full production policy. Document what it does not measure.

## Use-case change

**Outcome:** a trader or scheduler can identify a loading-terminal discrepancy, get an evidence-backed LLM explanation, and complete the existing independently reviewed local exception-case path.

**Scope:** add `TERMINAL_MISMATCH` to deterministic reconciliation in `domain.py`. The `load_terminal` fields already exist on contracts and nominations. `CARGO-1005` nominates Demo Terminal B while `DEAL-1005` specifies Demo Terminal A; its other baseline checks pass.

Update `CHECKED_DIMENSIONS` and `CHECK_VERSION` in `models.py`, the agent instructions and scope wording, focused tests and a new evaluation case. Replace the existing terminal-not-checked scope assertion with assertions for the implemented rule. Do not weaken quantity, date, authorization, approval or retry checks.

Reuse the existing LLM endpoint, native reconciliation tool, evidence ledger, full assessed draft and store. Do not let the model calculate the rule or silently authorize a substitute terminal.

**Do not add:** market forecasts, trading signals, prices, demurrage estimates, real counterparty/vessel data, ETRM writes, nomination amendments, extra agents or cloud provisioning.

**Accept when:**

1. Mismatched terminals produce `TERMINAL_MISMATCH` with actual expected/observed terminal values and both source IDs.
2. Matching terminals produce no new finding; other implemented discrepancies are preserved.
3. The LLM uses the reconciliation result, explains the discrepancy and cites the correct records.
4. A requested exception includes the full finding and updated scope/version, but records no case before review.
5. Guest/other-desk access, self-approval and unapproved recording are denied.
6. Changing the nomination or check version after review invalidates fresh recording.
7. Reviewed recording and same-ID retries produce exactly one local case.
8. Existing quantity/date, unit/grade, identity/history, timeout and approval checks still pass.

**Evidence:** focused tests, the full suite, a saved control evaluation, actual endpoint-backed CLI results, SME review and an explicit statement of real model inference versus simulated case recording.

If you bring your own application, replace this brief with the same fields: outcome, actor/data boundary, scope, exclusions, acceptance cases, verification commands, integration dependencies and unresolved production gaps. Use approved non-production inputs.
