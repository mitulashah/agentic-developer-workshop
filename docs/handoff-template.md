# Build handoff

Fill this in for the slice actually completed. Keep secrets and sensitive inputs
out of the public checkout.

## What works

Describe the Gulf gas position, cause, selected alternative and verified path:
versioned synthetic evidence -> exact reconciliation -> real-LLM recommendation
-> immutable proposal -> named-human approval/revalidation -> mocked atomic
delivery/storage nomination update -> durable receipt.

Identify which steps are deterministic, model-backed, synthetic or genuinely
integrated. Record a genuine model call as **not run** unless observed.

## Saved version, setup and time

Record version (0.4.0), commit/branch where applicable, Python/dependency versions,
`LLM_ENDPOINT`/`LLM_MODEL`/`LLM_API_KEY` by name only, access dependencies and
server-side configuration. No credentials/tokens.

Record state directory/`position.sqlite`, source-book path and versions. Confirm
legacy `supply-trading.sqlite` was preserved. Include simulated start/current time,
gas day, deadline and the fact restart doesn't reset the clock. Explain how a
fresh isolated state directory resets the demo.

## Run it again

Give exact install, preflight, position, run, show, approve/reject/modify, monitor,
recovery, UI, test and evaluation commands appropriate to the verified slice.
Normal approve both authorizes and submits; `execute` is authorized-pending
recovery, not an ordinary second step. Use `approve --fault lost_response`
then same-ID `execute` for the uncertainty demo. Record the named approval actor
for pending recovery; completed receipts may be recovered by their visible
proposal owner or a desk authorizer.

Identify public synthetic inputs, baseline/candidate results, metadata, traces,
draft fingerprints and receipt IDs. Preserve unfinished reporting exercises and
state whether participant comparison/gate acceptance was actually completed.

## Results and acceptance

Record expected/actual cases, failures, SME decision and collected measurements.
Separate local control timing/SDK transport checks from live-model latency/
quality. Include missing confirmation, constrained storage, desk denial, changed
source, deadline, modification and same-ID atomic recovery evidence.

For the default position, verify long 15,000; delivery 67,000/storage nomination
15,000; invented 1,800 versus potential 24,000; physical inventory still 40,000
at submission; commodity inventory exposure still 15,000.

## Limitations and production gaps

No real Endur/ETRM, pipeline, Teams, sale execution, money movement or physical
inventory settlement. Persona selection isn't authentication; fingerprint
binding isn't a digital signature or compulsory four-eyes policy. Indicative
sell-excess isn't executable; leave-imbalance is outside nomination-only scope.

List unresolved model calls/behavior, identity/authorization, source freshness,
concurrency/idempotency, real gateway, secret handling, availability, retention,
telemetry and deployment needs. Optional Day 4 doesn't solve them automatically.

## Agreed next work

List concrete actions and owners/dates only when agreed. Mark unassigned work
explicitly. Required Days 1-3 work cannot depend on Day 4; no broad auto-trading
extension is implied.
