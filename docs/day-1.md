# Day 1: understand the build before changing it

Configure an approved LLM endpoint before the session. The demonstration uses
real inference with fake operational records and a human-authorized local
nomination gateway. Start timed state only when ready.

## Work through the agenda

| Time | Activity | Work in this repo |
|---|---|---|
| 9:00-9:15 | Opening and outcomes | Run preflight; agree success and boundaries. |
| 9:15-10:00 | Use-case walkthrough | Describe the demand change, evidence, nomination decision and named human. |
| 10:00-10:45 | Current-build demonstration | Inspect a position, prepare, approve/submit and show a blocked case. |
| 11:00-12:00 | Priority technical topics | Inspect typed workflow, native tools, deterministic checks and approval/gateway contract. |
| 1:00-1:45 | Concepts and architecture | Separate model recommendations from exact calculation and authorization. |
| 1:45-2:30 | Tools, grounding, context and memory | Exercise source access, freshness and history isolation. |
| 2:45-3:30 | Engineering walkthrough | Follow approval, atomic changes, receipt recovery, monitor and traces. |
| 3:30-4:15 | Build and evaluation plan | Choose one bounded extension and save representative baseline cases. |
| 4:15-4:30 | Readiness checkpoint | Save scope, commands, evidence and unresolved dependencies for Day 2. |

Breaks: 10:45-11:00 and 2:30-2:45. Lunch: 12:00-1:00.

## Describe the Supply & Trading scenario

The Gulf Coast desk bought/has 82,000 MMBtu for January 15, 2027. Demand falls
from 82,000 to 67,000. The plant delivery nomination is still 82,000, with no
storage injection nomination. `POS-GAS-1001` is therefore long **15,000 MMBtu**.

A fresh demo clock is January 14, 2027, 08:45 America/Chicago; the nomination
deadline is 09:30 CT. There are initially **45 minutes**, not an unlimited
review window. The clock persists and advances with wall time.

The agent compares options and prepares delivery **67,000** plus storage
injection **15,000** as one atomic mocked change. Storage inventory is
40,000/80,000; injection limit is 20,000, available storage-route capacity 15,000
and delivery maximum 90,000. Estimated fee/routing is **1,800** using invented
0.08 + 0.04 assumptions, compared with potential **24,000** penalty using 1.60.
These aren't real rates or guaranteed savings.

This solves the nomination allocation problem, not the commodity exposure.
Storage isn't physically injected at submission and the 15,000 remains inventory
exposure. Delivery-only reduction doesn't eliminate bought gas. Selling is
indicative without firm quote/credit/execution integration; accepting imbalance
is outside the nomination-only lab.

Discuss:

1. Which feed proves purchases, availability, revised demand and confirmation?
2. Is an observed difference a real operational cause or contradictory evidence?
3. Which capacity, storage and deadline checks make the option feasible?
4. What exactly can the named human authorize, and what remains outside the lab?
5. What result would you refuse to call success?

Use public synthetic notes only. Read the [architecture](architecture.md).

## Demonstrate what exists

Use the [setup walkthrough](setup.md) or [local UI](ui.md):

```powershell
python -m workshop_lab preflight
python -m workshop_lab position POS-GAS-1001 --user scheduler
python -m workshop_lab run "Prepare an action for POS-GAS-1001" --user scheduler --session day1
python -m workshop_lab show "<draft-id>" --user trader
python -m workshop_lab approve "<draft-id>" --fingerprint "<exact-fingerprint>" --user trader
python -m workshop_lab position POS-GAS-1002 --user scheduler
python -m workshop_lab position POS-GAS-1003 --user scheduler
python -m workshop_lab position POS-GAS-1004 --user scheduler
```

Identify evidence versions, exact quantities, model recommendation, prepared
payload, human authorization and gateway receipt. `position` isn't an offline
agent. A proposal changes nothing. **Approval both authorizes and submits** after
application revalidation; there is no separate reviewer-to-owner record step.
An authorized scheduler may approve their own agent-generated proposal.

Show healthy, missing-confirmation and constrained-storage behavior. Missing,
stale or contradictory evidence, insufficient capacity/storage and a passed
deadline must prevent executable proposals. Don't relabel blocked input healthy.

If endpoint access isn't configured, show diagnostics/control tests but record
live inference as **not run**. No genuine configured model call has yet been
demonstrated; do not substitute a test double.

## Follow the code boundary

In `src\workshop_lab\engine.py`, find the typed
`gather -> reconcile_position -> recommend -> prepare_action` workflow.
Follow the domain, knowledge, live integration and store paths.

Find native `read_position` and `reconcile_position`. Reconciliation must
actually be called. `Plan.alternative_id` identifies an allowed alternative;
Python derives the immutable exact payload. The model cannot choose an identity,
invent executable quantities, authorize or submit.

Follow fingerprint validation and latest-source/clock/capacity/deadline
revalidation at approval. Confirm both nomination changes and the durable
receipt share the mock atomic commit. Receipt recovery isn't a new write.

## Exercise grounding, history and monitoring

```powershell
python -m workshop_lab position POS-GAS-2001 --user trader
python -m workshop_lab position POS-GAS-2001 --user other_desk
python -m workshop_lab search "gas" --user analyst
python -m workshop_lab history --user scheduler --session day1
python -m workshop_lab history --user analyst --session day1
python -m workshop_lab monitor --interval 10 --cycles 2 --user scheduler
```

Source filtering happens before the model sees content. Scheduler/trader are
authorized Gulf personas; analyst is read/request only, other_desk is North gas
only, guest has no access. Persona selection isn't authentication.

History is scoped by principal/session and is untrusted context, not magic memory.
An unchanged monitor poll should not call the model repeatedly. With `--book
<path>`, replay an edited versioned fake record and observe changed actionable
evidence without autonomous submission.

Use [the recovery walkthrough](setup.md#uncertain-response-and-same-id-recovery):
`approve --fault lost_response` commits but reports uncertainty; `execute` with
the same draft ID recovers the receipt. Ordinary approval already submits;
don't manufacture a second execution requirement. Pending recovery requires
the same named approval actor.

## Select the next slice

Choose **one new operational cause or constraint**, such as a bounded
storage-route restriction with versioned evidence and exact feasibility checks.
Alternatively, build a **validated synthetic firm-quote comparison** with
freshness, quantity and credit eligibility checks while keeping market execution
disabled. Agree which fields/cases are new rather than claiming a bundled
unfinished fixture exists.

Use [the build brief](task-briefs.md#use-case-change). Keep scope to one
deterministic extension, grounded explanation and the existing human-authorized
nomination path. No broad auto-trading, new agents or real system writes.

```powershell
python -m workshop_lab evaluate --state-dir artifacts\day1 --out artifacts\day1\baseline.json
python -m pytest
```

Save scope, actual baseline results, relevant traces and integration gaps.
Explain real inference versus deterministic checks and mock operations. Day 2
starts with Copilot reporting practice; Day 3 must finish required work.
