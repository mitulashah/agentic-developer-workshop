# Handoff template

Copy this template into your handoff notes. Do not include credentials or private data.

## What you built

- Question or behavior you changed:
- Sources used and their mode (simulated or live):
- Negative case covered:
- Files changed:

```powershell
git --no-pager diff --stat
```

## Setup

- Python version:
- Install command: `python -m pip install -e '.[dev,ui,research]'`
- Environment variables set (names only, no values): `LLM_ENDPOINT`, `LLM_MODEL`,
  `LLM_API_KEY`, any `RESEARCH_<SOURCE>_MODE`
- State directory (default `artifacts\research`):

## How to run it

Replace the file path and question with your own examples.

```powershell
python -m workshop_lab research status
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research preflight
python -m workshop_lab research ask "Summarize gas evidence with citations and limitations."
python -m workshop_lab research evaluate --out artifacts\research\handoff-local.json
python -m workshop_lab research ui
```

## Evidence

For each key evidence item, list:

| Source | Mode | Evidence ID | Units | Observation or filing period | Citation or page |
|---|---|---|---|---|---|
| | | | | | |

Note any evidence that is stale, contradictory or could not be extracted.

## Checks and results

| Check | Command | Result |
|---|---|---|
| Unit tests | `python -m unittest -v` | |
| Pytest | `python -m pytest` | |
| Lint | `python -m ruff check .` | |
| Format | `python -m ruff format --check .` | |
| Research evaluation | `python -m workshop_lab research evaluate` | |
| Comparison acceptance | `python acceptance.py --stage compare` | |
| Gate acceptance | `python acceptance.py --stage gate` | |

Record the actual result of each command. Leave a row blank if you did not run it.
List any trace IDs or run artifact paths you want a reviewer to look at.

## Open issues and next steps

- Known problems:
- Missing source access or configuration:
- Suggested next change:
