# Repository context

This is a public, synthetic Supply & Trading Position Exception Agent workshop.
The configurable real-LLM application is separate from unfinished participant
report comparison and gate exercises.

- Read the task brief and relevant tests; state acceptance criteria before editing.
- Keep changes bounded. Don't implement the next participant exercise.
- Preserve `report.py`, `test_report.py`, `acceptance.py`, practice fixtures and
  `policy.json` as exercises; comparison/gate acceptance starts red.
- Keep instructor answers outside the participant checkout and Copilot context.
- Use public synthetic data only; no customer records, secrets or private decks.
- Version 0.4.0 uses `position.sqlite`. Preserve old `supply-trading.sqlite` and
  `lab.sqlite`; don't reuse legacy state as position state.
- The agent requires `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY`, server-side.
  Use the pinned v1 Chat Completions adapter, not a silent Responses API switch.
- Keep the real Microsoft Agent Framework typed path:
  `gather -> reconcile_position -> recommend -> prepare_action`.
- Native `read_position` and `reconcile_position` tools are read-only and scoped
  to the application principal. Require an actual reconcile tool call.
- Test doubles/simulated HTTP transports are not the live agent. Inference failure
  is not deterministic success; control evaluation is not live-model quality.
- Calculate exact Decimal quantities, causes, evidence freshness, constraints,
  costs and nomination payloads in Python. Never invent a density conversion.
- `Plan.alternative_id` selects a validated alternative, not model-authored
  executable quantities or arbitrary action names.
- POS-GAS-1001 is long 15,000 MMBtu: 82,000 available minus 67,000 revised demand.
  Prepare delivery 82,000 -> 67,000 AND storage injection 0 -> 15,000 atomically.
- Nomination submission doesn't move storage inventory or sell purchased gas.
  The 15,000 MMBtu remains commodity inventory exposure.
- Cost assumptions (0.08 + 0.04 versus 1.60 per MMBtu) are invented, not real rates.
- Selling excess is indicative only; no firm quote/credit/market connector.
  Leaving imbalance is outside executable nomination-only scope.
- Missing/stale/contradictory evidence, insufficient capacity/storage and a passed
  deadline must block executable proposals. Don't hide uncertainty.
- The agent cannot authorize or submit. A named human trader OR scheduler binds
  authorization to the exact immutable fingerprint.
- Approval revalidates latest source versions, clock, capacity and deadline, then
  submits to the local mocked gateway in that same explicit action.
- Do not add an artificial reviewer -> owner record step or compulsory four-eyes
  rule. An authorized requester may approve their own agent-generated proposal.
- Reject/modify are exact-fingerprint decisions. Modify creates a fresh unapproved
  proposal and supersedes the old one; old approval never transfers.
- Preserve atomic delivery/storage version update, durable audit receipt and
  same-ID uncertain-response recovery. `execute` is recovery for authorized pending
  work, not a normal second approval step.
- `approve --fault lost_response` commits then reports uncertainty; same-ID
  `execute` recovers. Pending work requires the named approval actor; submitted
  receipts are recoverable by the visible owner or a desk authorizer.
- Keep `--book` supported on run/position/monitor/search/approve/modify/execute/ui
  and consistent through proposal, revalidation and recovery.
- Personas aren't authentication: scheduler/trader authorize Gulf gas; analyst
  reads/requests only; other_desk is North gas only; guest has no access.
- The simulated clock is persisted and advances with wall time. Restart doesn't
  reset the Jan 14, 2027 09:30 CT deadline; fresh state resets the demo.
- Monitor rereads versioned fake JSON and invokes the real agent only for changed
  actionable evidence. It cannot approve or make autonomous external writes.
- Streamlit reuses Python/SQLite controls, fresh connections and loopback binding.
  Keep Positions/Human approval/Submissions, Prepare action/Investigate position,
  Prepared action, Approve submission/Reject/Modify proposal and Recover submission
  wired to the backend. Rejection reason is required; Delivery quantity (MMBtu)
  derives a fresh unapproved proposal. Missing model configuration disables only
  agent actions. No UI CSS or visual-polishing work is needed.
- No real Endur, pipeline, Teams, trade execution or money movement.

Run focused checks first, then the relevant existing validation:

```text
python -m unittest -v
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m workshop_lab evaluate
```

Use `python acceptance.py --stage compare` only for the comparison exercise and
`python acceptance.py --stage gate` only for the gate exercise. Don't weaken
acceptance or edit fixtures to get a green run. Review actual output, the diff and
checks before declaring completion; record live-model verification as not run
until a genuine configured call has been observed.
