# Keep the task small enough to verify

Use these briefs with Copilot. Ask it to inspect the relevant files and explain
its plan before editing. You own acceptance and final review.

## Guided lab: comparison

**Outcome:** compare evaluation runs by case ID so an unchanged passing total
can't hide a regression.

**Scope:** `report.py`, focused tests in `test_report.py`. Preserve summary and
validation. Don't edit fixtures/acceptance, add dependencies, change the position
agent or implement the policy gate yet. This participant feature starts unfinished.

**Input:** two JSON files, each exactly `{"cases": [...]}`. Each case has exactly
a unique non-empty string `id`, Boolean `passed` and non-negative integer
`latency_ms`. Boolean latency is invalid.

**Command:** `python report.py --compare <baseline> <candidate>`.

**Output:** one JSON object containing exactly these sorted ID lists:

| Field | Meaning |
|---|---|
| `regressed` | Shared case passed in baseline, fails in candidate. |
| `fixed` | Shared case failed in baseline, passes in candidate. |
| `unchanged` | Shared case has the same pass/fail result. |
| `missing` | Baseline ID absent from candidate. |
| `added` | Candidate ID absent from baseline. |

**Exit codes:** 1 if regressed/missing is non-empty; 0 otherwise; 2 for invalid
input/arguments. Errors go to stderr without success JSON. A pre-existing failure
isn't a new regression.

**Evidence:**

```powershell
python -m unittest -v
python acceptance.py --stage compare
python report.py fixtures\baseline.json
```

The summary remains unchanged and exits 1. Test duplicate IDs, malformed
Booleans, missing IDs and ordering. Generic fixtures remain generic synthetic
practice data, not live position-agent/model measurements.

## Paired lab: policy gate

**Outcome:** add an explicit testable gate without changing comparison semantics.

**Scope:** `report.py`, focused `test_report.py` tests. Preserve comparison and
summary; don't change fixtures, `policy.json` or acceptance, add cloud calls or
replace application evaluation. This participant stage also starts red.

**Command:** `python report.py --compare <baseline> <candidate> --policy <policy-file>`.

**Policy:** exactly `{"max_latency_ms": <non-negative integer>}`. Booleans,
strings, negative values and extra fields are invalid. Policy without comparison
is invalid.

**Gate:** PASS only if no baseline pass regresses, no baseline ID disappears and
every candidate case has `latency_ms <= max_latency_ms`.

**Output:** the five comparison lists, `decision` (`PASS`/`FAIL`) and sorted
unique `reasons`. Collect all applicable codes: `REGRESSION`, `MISSING_CASE`,
`LATENCY_LIMIT`.

**Exit codes:** 0 PASS, 1 FAIL, 2 invalid input/arguments.

```powershell
python -m unittest -v
python acceptance.py --stage gate
```

Check 950 versus 949 on `good`, whose maximum latency is 950. An added ID must
not hide a missing baseline ID. Preserve all failure reasons. Document that the
gate doesn't establish complete answer quality or production readiness.

## Use-case change

**Outcome:** a trader/scheduler understands one additional physical-position
cause or constraint and gets a grounded recommendation through the existing
named-human-authorized mocked nomination path.

**Choose one bounded extension:**

- A specific new versioned route/injection restriction or operational cause,
  with exact feasibility checks and a clear effect on the allowed nomination
  alternative. Agree new synthetic fields/cases explicitly; don't assume an
  unfinished extension fixture is already bundled.
- A **validated synthetic firm-quote comparison**: explicit quantity, price,
  expiry/version and credit eligibility checks. A quote can become eligible for
  comparison, but selling remains non-executable without a separately approved
  market connector. This lab doesn't add that connector.

**Scope:** typed synthetic evidence, deterministic domain rule, agent explanation/
scope wording, focused tests and an evaluation case. Reuse
`gather -> reconcile_position -> recommend -> prepare_action`, native
`read_position`/`reconcile_position`, `Plan.alternative_id`, Python-derived
immutable payloads, exact fingerprints and the local gateway. Keep instructor
report answers out of the participant checkout.

**Preserve the default contract:** `POS-GAS-1001` bought/available 82,000 MMBtu,
prior demand 82,000, revised demand 67,000, delivery nomination 82,000, storage
injection zero. Long is 15,000. Recommended action is delivery 67,000 plus storage
injection 15,000 atomically. Inventory 40,000/max 80,000, injection limit 20,000,
storage-route availability 15,000, delivery maximum 90,000. Invented
0.08 + 0.04 gives 1,800 versus potential 24,000 at 1.60.

**Do not add:** cargo contract/terminal rules, broad auto-trading, model-authored
quantities, invented density conversion, a reviewer-to-owner record sequence,
compulsory four-eyes, real Endur/pipeline/Teams, market execution, money movement,
instant storage movement, cloud provisioning or UI visual polishing.

**Accept when:**

1. New evidence is versioned/freshness-labelled; exact Decimal units/quantities
   are validated. Distinguish an operational cause from contradictory evidence.
2. Matching/no-change input doesn't manufacture an exception. Missing/stale/
   contradictory evidence or failed constraints blocks executable proposals.
3. Native reconciliation actually runs; the LLM cites/explains its result.
   The structured alternative selection cannot override Python constraints.
4. A requested action prepares both exact nominations; no write happens before
   named-human approval. Sell/leave-imbalance aren't silently executable.
5. Trader OR scheduler can authorize Gulf gas, including their own requested
   proposal. Analyst cannot authorize, other_desk stays North gas, guest gets none.
6. Approval binds the exact fingerprint and revalidates latest versions,
   clock, storage/capacity and deadline before the same-action submission.
7. Reject submits nothing. Modify supersedes the old draft and produces a fresh
   unapproved payload; default delivery 68,000 derives storage 14,000 and residual
   1,000 within policy. Old consent never transfers.
8. Both nominations/version/receipt commit atomically. `approve --fault
   lost_response` and same-ID `execute` recovery create one receipt/update only.
   Pending recovery requires the named approval actor; completed receipts are
   recoverable by the visible proposal owner or a desk authorizer.
9. Simulated clock persists/advances across restart. Fresh isolated state resets
   the demo. Monitor rereads changed fake evidence, avoids unchanged model calls
   and never approves/submits.
10. Submission doesn't change physical inventory or eliminate the 15,000
    commodity long. Costs/rates are clearly invented and indicative.
11. Healthy `POS-GAS-1002`, missing-confirmation `POS-GAS-1003`,
    constrained-storage `POS-GAS-1004` and cross-desk `POS-GAS-2001` retain their
    boundaries.
12. Existing exact-value, access/history, source-freshness, deadline, approval,
    atomicity and recovery checks still pass.

**Evidence:** focused/existing tests, saved per-case control evaluation, actual
configured endpoint-backed results, exact payload/receipt inspection and SME
review. Record model inference, deterministic checks and mock submission
separately. If no genuine model call is available, mark that acceptance not run;
don't substitute a deterministic test double.

For another approved use case, keep the same brief fields: outcome, actor/data
boundary, scope, exclusions, acceptance cases, commands, dependencies and
unresolved production gaps. Use public synthetic inputs.
