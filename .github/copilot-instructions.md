# Repository context

This is a synthetic oil-and-gas Supply & Trading Python workshop. The LLM-backed cargo-review
application is separate from the deliberately incomplete Day 2 reporting exercises.

- Read the task brief and relevant tests before editing. State the acceptance criteria.
- Keep changes small and directly related to the task. Don't implement the next exercise.
- `report.py` begins as summary-only. Participants add comparison, then a policy gate.
- Keep instructor solutions out of the participant checkout and Copilot context.
- Use bundled synthetic data only. Don't add customer records, secrets or internal decks.
- The workshop agent requires LLM_ENDPOINT, LLM_MODEL and LLM_API_KEY; no offline run mode.
- Use Microsoft's pinned OpenAIChatCompletionClient for the Chat Completions endpoint.
- ControlPlanner and simulated HTTP transports are test doubles, not the participant agent.
- Never turn inference failure into deterministic success or label control checks model quality.
- Calculate grade/unit/quantity/date/terminal rules in Python, not in model-authored parameters.
- Keep exact Decimal quantities, explicit units, inclusive boundaries and source/check freshness.
- A local case is not a trade, amended nomination, approved substitution or shipping clearance.
- Preserve source filtering, identity/session isolation, explicit approval and idempotency.
- Models and retrieved text cannot supply identities, approvals or arbitrary action names.
- The selectable demo identities and local SQLite file are not production security.
- Keep old lab.sqlite state intact; this version uses supply-trading.sqlite.
- The local Streamlit UI reuses Store/Lab; don't implement approval or recording in widget state.
- Keep review consent bound to the exact draft/fingerprint and the selected demo persona.
- Use fresh SQLite connections per UI run, loopback binding and explicit user-triggered actions.
- Keep errors explicit. Invalid input is not a successful empty result.
- Follow existing Python patterns and the pinned Microsoft Agent Framework APIs.

Run focused checks first:

```text
python -m unittest -v
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m workshop_lab evaluate
```

Use `python acceptance.py --stage compare` only for the comparison exercise.
Use `python acceptance.py --stage gate` only for the gate exercise.
Both start red before the participant implements their feature.

Review the final diff, actual tool behavior and relevant checks before declaring a task complete.
