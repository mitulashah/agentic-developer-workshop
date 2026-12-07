# Get the lab running

Use Python 3.12 if you have a choice. Git and Python are required; Copilot access
is for Day 2 development practice, not for calling the application model.

## Install locally

From the repository root in PowerShell:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev,ui]"
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

If activation is blocked, use `.\.venv\Scripts\python.exe` instead of `python`.
Don't change machine-wide policy. A CLI-only installation can omit the `ui`
extra. `requirements.lock` is a constraint set used with the editable install,
not a standalone package list. Use an approved proxy/package setup if needed;
don't disable TLS verification.

## Configure the real LLM

Edit `.env` locally, or set the same process variables:

```dotenv
LLM_ENDPOINT=https://your-approved-inference-endpoint.example/v1/
LLM_MODEL=your-model-or-deployment
LLM_API_KEY=replace-with-your-key
```

Use your administrator's approved **OpenAI-compatible Chat Completions base
URL ending in `/v1/`**, not `/chat/completions` or a project-management URL.
The endpoint/model must support function calls and JSON-schema structured
output. The pinned adapter uses v1 Chat Completions, not the Responses API.
The CLI loads local `.env`; process variables take precedence. The API key is
server-side, never an argument or browser field.

Questions, bounded context and synthetic evidence go to that endpoint and may
incur charges. There is no default model, implicit provider, fake success or
offline agent fallback. Missing configuration and inference errors stay errors.
The lab does not provision a deployment or require a hosted agent.

```powershell
python -m workshop_lab preflight
python -m unittest -v
python -m pytest
python -m workshop_lab evaluate
python report.py artifacts\evaluation.json
```

Preflight checks local configuration/framework setup; it does not make a model
call or prove endpoint access. Tests/evaluation use deterministic doubles and
simulated transports. They check controls and SDK wiring, not live-model quality.
No genuine configured model call has yet been demonstrated. Record one only
after observing actual `run` output and tool results.

## Start with a fresh clock

Version **0.4.0** uses `artifacts\position.sqlite` by default. Old
`supply-trading.sqlite` and `lab.sqlite` are preserved, not reused or migrated.

Fresh position state starts the simulated clock at **January 14, 2027, 08:45
America/Chicago**, gas day **January 15**, nomination deadline **09:30 CT**.
The clock is persisted and advances with wall time. Restarting does not reset
the deadline. Install/configure before starting the timed walkthrough.

Use a new isolated state directory to restart the 45-minute demo. Pass the same
directory on every related command:

```powershell
python -m workshop_lab position POS-GAS-1001 --state-dir artifacts\position-demo-1
python -m workshop_lab run "Prepare an action for POS-GAS-1001" --user scheduler --state-dir artifacts\position-demo-1
```

A fresh directory resets clock/local state, not the contents of a separately
edited source book. Use another new directory for independent runs; don't delete
previous receipts to hide a failure.

## Inspect and prepare

For a default-state walkthrough:

```powershell
python -m workshop_lab position POS-GAS-1001 --user scheduler
python -m workshop_lab run "Prepare an action for POS-GAS-1001" --user scheduler --session first-run
```

`position` is a deterministic diagnostic, **not an offline agent**. `run`
invokes the real Microsoft Agent Framework agent. It must call the native
read-only `reconcile_position` tool before returning a structured plan.

Check the result against these exact assumptions:

- Available/bought: 82,000 MMBtu. Prior demand: 82,000. Revised demand: 67,000.
- Existing nominations: 82,000 delivery; zero storage injection.
- Long: 15,000. Prepare delivery **67,000** and storage injection **15,000**
  together, not delivery-only.
- Storage inventory: 40,000 of 80,000. Injection limit: 20,000. Storage-route
  availability: 15,000. Delivery maximum: 90,000.
- Invented cost: `15,000 × (0.08 + 0.04) = 1,800`; potential penalty:
  `15,000 × 1.60 = 24,000`.

Submitting nominations doesn't instantly inject gas: inventory stays 40,000.
The 15,000 remains commodity inventory exposure. Sell-excess is only indicative
without firm quote/credit/execution integration; leaving imbalance is outside
executable scope.

Copy the draft ID and exact fingerprint from your own output. Don't reuse a
fingerprint from an earlier run.

## Approve and submit in one action

```powershell
python -m workshop_lab show "<draft-id>" --user trader
python -m workshop_lab approve "<draft-id>" --fingerprint "<exact-fingerprint>" --user trader
```

Inspect evidence, alternative, delivery/storage before-and-after quantities,
source versions, remaining time and fingerprint. **Approve authorizes AND
submits**. Application code revalidates latest records, clock, capacity, storage
and deadline before one atomic mocked nomination update and durable audit
receipt. No real operational system is changed.

`scheduler` or `trader` may authorize Gulf gas. The scheduler who requested the
proposal may also approve it. There is no separate reviewer-to-owner record
sequence or compulsory four-eyes rule. `analyst` can read/request but not
authorize; `other_desk` is North gas only; `guest` has no access. Anyone can select
a demo persona, so this is not authentication.

A stale/missing/contradictory source, changed version, insufficient capacity or
passed deadline blocks fresh submission. Reconcile and inspect a fresh proposal
rather than transferring old consent to changed parameters.

## Reject or modify instead

Use a **separate, still-unapproved proposal** for each branch:

```powershell
python -m workshop_lab reject "<draft-id>" --fingerprint "<exact-fingerprint>" --reason "Need updated supply confirmation" --user trader
python -m workshop_lab modify "<another-draft-id>" --fingerprint "<that-exact-fingerprint>" --delivery-quantity 68000 --user trader
```

Rejection records a human decision and reason; it submits nothing. Modification
creates a fresh **unapproved** proposal, returns a new ID/fingerprint and
supersedes the old one.

For the default position, delivery 68,000 derives storage 14,000 in Python.
Scheduled delivery plus storage still equals 82,000; the residual against
67,000 plant demand is **1,000 MMBtu**, visible and allowed only within policy.
The modified option is not the original demand-matching recommendation and does
not remove commodity long exposure. Inspect its costs/constraints/evidence,
then approve its **new** fingerprint if acceptable. Out-of-policy modifications
must be blocked, not silently accepted.

## Uncertain response and same-ID recovery

Normal approval already submits; don't teach `approve` then `execute` as two
required steps. `execute` is only for an **authorized pending** draft or receipt
recovery. It cannot authorize an unapproved draft.

```powershell
python -m workshop_lab approve "<draft-id>" --fingerprint "<exact-fingerprint>" --user trader --fault lost_response
python -m workshop_lab execute "<same-draft-id>" --user trader
```

Start with a fresh unapproved proposal. The approval fault authorizes and commits
the mock submission, then reports an uncertain response. Retry the same draft ID
to recover its durable receipt, with no second delivery/storage update. Don't
create another proposal because the response was lost.

`execute` defaults to `scheduler`; pass `--user` explicitly in recovery examples.
An authorized-pending submission must be resumed by the **same named actor who
approved it**. A completed receipt may be recovered by its visible proposal
owner or a desk authorizer. `execute --fault lost_response` also supports the
mock fault on already-authorized pending work; it cannot authorize a fresh draft.

A completed draft ID returns its existing receipt even after later source
changes or the deadline. That is recovery, not permission for a fresh write.

```powershell
python -m workshop_lab execute "<completed-draft-id>" --user trader
```

This optional receipt-recovery command isn't a second submission step.

## Monitor fake operational changes

```powershell
python -m workshop_lab monitor --interval 10 --user scheduler
python -m workshop_lab monitor --interval 10 --cycles 2 --user scheduler
python -m workshop_lab monitor --interval 10 --book "<synthetic-book-path>" --user scheduler
```

Without `--cycles`, polling continues until Ctrl+C. `--cycles 2` is a bounded
demo. Monitoring rereads the fake JSON and calls the **real agent only for changed
actionable evidence**; unchanged polls don't generate repeated model requests.
It can prepare proposals, never authorize or submit.

For replay, use an approved synthetic copy of the bundled book, edit its
operational records and explicit versions/freshness, and keep `--book` consistent
for diagnosis, preparation, approval, modification and recovery. `--book` is
supported by `run`, `position`, `monitor`, `search`, `approve`, `modify`, `execute`
and `ui`, not by `show` or `reject`. The monitor rereads that
edited file; don't simulate a healthy update by suppressing a stale/contradictory
feed. Exact quantities use decimal strings and explicit MMBtu units. Missing
confirmation, contradictions, capacity failures and expired deadlines remain
visible blockers. No real ETRM/pipeline/Teams polling or external writes occur.

## Try the case and access boundaries

```powershell
python -m workshop_lab position POS-GAS-1002 --user scheduler
python -m workshop_lab position POS-GAS-1003 --user scheduler
python -m workshop_lab position POS-GAS-1004 --user scheduler
python -m workshop_lab position POS-GAS-2001 --user trader
python -m workshop_lab position POS-GAS-2001 --user other_desk
python -m workshop_lab search "gas" --user analyst
python -m workshop_lab history --user scheduler --session first-run
python -m workshop_lab history --user analyst --session first-run
```

| Position | Expected boundary |
|---|---|
| `POS-GAS-1001` | Long 15,000; balanced delivery/storage option if evidence/clock permit. |
| `POS-GAS-1002` | Healthy; don't manufacture an exception. |
| `POS-GAS-1003` | Missing confirmation; no executable proposal. |
| `POS-GAS-1004` | Storage constrained; no executable storage proposal. |
| `POS-GAS-2001` | North gas; not visible to Gulf personas. |

More cases may be added. An empty authorized search isn't proof that no record
exists. A shared session name must not share history across principals.

## Local UI and reporting exercises

```powershell
python -m workshop_lab ui
python -m workshop_lab ui --port 8502 --state-dir artifacts\position-ui-demo
```

Open http://127.0.0.1:8501, or the selected port. The [UI guide](ui.md) covers
**Positions**, **Human approval** and **Submissions**. Use **Prepare action** /
**Investigate position**, inspect the **Prepared action**, then **Approve
submission**, **Reject** or **Modify proposal**. **Recover submission** handles
authorized-pending work or an existing receipt through the same Python/SQLite
controls. Missing model configuration disables agent actions only, not position
inspection or existing human decisions. Stop with Ctrl+C.

The Day 2 [comparison and gate briefs](task-briefs.md) are deliberately unfinished.
`python acceptance.py --stage compare` and `--stage gate` start red until
participants implement the matching report features. Don't edit `acceptance.py`,
fixtures or `policy.json` to force a pass. Summary input errors must remain
errors; failing summary cases exit 1. Document application errors as errors,
not successful empty output.

Workshop verification must distinguish deterministic controls, simulated gateway
receipts and actual model observations. No test result establishes real trading,
physical delivery, authentication or production readiness.
