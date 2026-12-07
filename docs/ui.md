# Local position-exception UI

Streamlit runs locally and uses the same Python/SQLite controls as the CLI.
The LLM endpoint is still real. The operational feeds and nomination gateway
are mocked. This is functional wiring of the existing UI, not a visual redesign.

## Start it

From the repository root:

```powershell
python -m pip install -c requirements.lock -e ".[dev,ui]"
python -m workshop_lab ui
```

Open **http://127.0.0.1:8501**. Configure `LLM_ENDPOINT`, `LLM_MODEL` and
`LLM_API_KEY` in local `.env` before requesting the agent. Settings stay
server-side; never display/paste the API key in a widget. Missing configuration
disables **agent actions only**, not position inspection, human decisions on
existing proposals or submission recovery. It must be explicit, not replaced by
a fake agent response. Deterministic inspection does not establish model
connectivity.

The server binds to loopback only. For an isolated demo:

```powershell
python -m workshop_lab ui --port 8502 --state-dir artifacts\position-ui-demo
```

Stop with Ctrl+C. Restart after changing endpoint configuration or Python code.
Restarting does **not** reset the nomination clock.

## Inspect the position, not just the answer

Select `scheduler` or `trader` and open `POS-GAS-1001` in **Positions**. The three
views are **Positions**, **Human approval** and **Submissions**. Inspect:

- **Positions:** book/desk, gas day, current simulated clock, deadline, physical
  long/short and clear actionable/blocked status.
- **Evidence:** versioned executed trades, supply, prior/revised demand,
  nominations, route limits/restrictions, storage, confirmation and indicative
  cost assumptions, including freshness or missing records.
- **Alternatives:** feasibility and comparison costs, with indicative sell-excess
  and out-of-scope leave-imbalance clearly non-executable.
- **Prepared action:** exact delivery/storage changes, selected `alternative_id`,
  source versions and immutable fingerprint.
- **Human approval:** **Approve submission**, **Reject**, **Modify proposal**.
- **Submissions:** durable local mocked nomination receipts, not exception cases,
  and **Recover submission** for authorized-pending or submitted work.

Python determines quantities, causes and constraints. The LLM explains evidence
and recommends; it cannot authorize or submit.

Check that 82,000 available minus revised demand 67,000 is long 15,000 MMBtu.
The recommended payload changes delivery **82,000 -> 67,000** and storage
injection **0 -> 15,000**, together. Storage is 40,000/80,000, injection limit
20,000, storage-route available 15,000 and delivery maximum 90,000.

The invented fee/routing estimate is `15,000 × (0.08 + 0.04) = 1,800`, versus a
potential `15,000 × 1.60 = 24,000` imbalance penalty. These aren't real rates or
guaranteed savings. Lowering delivery alone doesn't dispose of purchased gas.
Submission leaves physical storage inventory at **40,000** and commodity
inventory exposure at **15,000**.

## Make the named-human decision

1. In **Positions**, click **Prepare action**; **Investigate position** requests
   an explanation instead. Inspect actual model/tool output; a prepared proposal
   changes no nomination.
2. In **Human approval**, inspect the exact payload, fingerprint, evidence
   versions, costs/constraints and time remaining in **Prepared action**.
   Check **I reviewed both nomination legs, exposure, deadline and the exact payload.**
3. Click **Approve submission** as `trader` or `scheduler`. Application code binds
   authorization to that fingerprint, revalidates latest records/clock/capacity/
   storage/deadline, then submits atomically to the local mock in that action.
4. Open **Submissions** to inspect the durable receipt and both nomination changes.
   Refresh/recovery must return the same receipt, not submit again.

The requesting scheduler can also approve. There is no separate reviewer persona,
owner-only recording step or compulsory four-eyes policy. Persona selection isn't
authentication: anyone using this local UI can select a persona.

`analyst` can inspect/request Gulf gas but cannot approve. `other_desk` sees only
North gas; `guest` sees none. Don't implement these controls only by hiding
buttons—backend authorization must still deny forbidden operations.

Enter a **Rejection reason**, then use **Reject** to record a decision without
submitting. Set **Delivery quantity (MMBtu)**, then use **Modify proposal** to
derive a new unapproved proposal and supersede the old one.
For delivery 68,000, Python derives storage 14,000 and shows the 1,000 MMBtu
residual against revised plant demand, allowed only within policy. Inspect and
approve the **new** fingerprint; prior consent doesn't transfer.

## Show blockers and recovery honestly

Missing confirmation (`POS-GAS-1003`), constrained storage (`POS-GAS-1004`),
stale/missing/contradictory evidence and a passed deadline prevent an executable
proposal/submission. `POS-GAS-1002` is healthy; don't manufacture an exception.
`POS-GAS-2001` is North gas, not a Gulf result.

An uncertain response isn't proof of failure. Recover using the same draft ID
and **Recover submission**. Authorized-pending work requires the same named
actor who approved it; a submitted receipt is recoverable by its visible proposal
owner or a desk authorizer. Normal approval already submits—recovery isn't a
required second UI step. A completed receipt can be recovered after deadline/
source changes without a new write.

The [CLI fault walkthrough](setup.md#uncertain-response-and-same-id-recovery)
uses `approve --fault lost_response` to commit and report uncertainty, then
`execute` with the same draft ID to recover. No artificial pending-state setup
is needed.

Default state is `artifacts\position.sqlite` in version 0.4.0; old
`supply-trading.sqlite` and `lab.sqlite` remain untouched. A fresh state directory
starts January 14, 2027, 08:45 America/Chicago for the January 15 gas day and
09:30 CT nomination deadline. Its clock persists and advances with wall time;
use a new isolated directory for another 45-minute demo.

Keep approval/submission state in Python/SQLite, not widget state. UI and CLI
must agree after refresh/restart. No real Endur, pipeline, Teams, trade, money or
physical inventory movement is connected. Don't expose the server or use
production transactions as workshop data.
