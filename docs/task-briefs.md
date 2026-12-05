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

**Outcome:** someone can ask about a laptop issue, get an available policy-backed answer, draft support and complete the existing reviewed simulated-ticket path.

**Scope:** add one original synthetic laptop policy to `knowledge.py`; add focused tests and evaluation cases. Reuse the typed workflow, current source filtering, approval and store. Keep existing cases passing.

**Do not add:** inventory credentials, real employee/device records, remote ticketing, permission changes, extra agents or cloud provisioning.

**Accept when:**

1. A normal laptop question returns the correct source and no action.
2. A requested laptop ticket produces the exact bounded draft and no ticket before approval.
3. The guest identity cannot read the policy or create a draft.
4. An unrelated or ambiguous question doesn't invent a source.
5. Reviewed execution and same-ID retries produce exactly one simulated ticket.
6. Existing identity, history, timeout and approval checks still pass.

**Evidence:** focused tests, the full application suite, a saved control evaluation, a reviewed CLI demonstration and an explicit statement of simulated versus real components.

If you bring your own application, replace this brief with the same fields: outcome, actor/data boundary, scope, exclusions, acceptance cases, verification commands, integration dependencies and unresolved production gaps. Use approved non-production inputs.
