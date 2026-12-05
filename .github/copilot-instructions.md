# Repository context

This is a synthetic Python agent-engineering workshop. The runnable service-request
application is separate from the deliberately incomplete Day 2 reporting exercises.

- Read the task brief and relevant tests before editing. State the acceptance criteria.
- Keep changes small and directly related to the task. Don't implement the next exercise.
- `report.py` begins as summary-only. Participants add comparison, then a policy gate.
- Keep instructor solutions out of the participant checkout and Copilot context.
- Use bundled synthetic data only. Don't add customer records, secrets or internal decks.
- Offline means no model/network calls. It still runs a real Agent Framework workflow.
- Never turn a live failure into offline success. Never label offline checks as model quality.
- Preserve source filtering, identity/session isolation, explicit approval and idempotency.
- Models and retrieved text cannot supply identities, approvals or arbitrary action names.
- The selectable demo identities and local SQLite file are not production security.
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
