# Lab 3: verify, evaluate and hand over

In this lab you finish one improvement to the research agent, evaluate it,
inspect its telemetry, run the improvement loop and hand the work over.

**Prerequisites:** Lab 2 complete. Steps marked **Model** need the model
settings from [setup](setup.md); the other steps run locally without them.

## 1. Finish one improvement

**Objective:** complete the change you started with GitHub Copilot in Lab 2.

```powershell
python -m pytest
git --no-pager diff --stat
```

**Expected:** existing tests pass and your new failure case is covered.
**Exercise:** show the behavior before and after your change and read the diff,
not only the test count.
**Troubleshooting:** narrow failures to the behavior you changed. Fix the code
rather than removing assertions or editing practice fixtures.

## 2. Evaluate locally, then against the model (Model)

**Objective:** check control cases locally, then check live answer quality.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\lab3-local.json
python -m workshop_lab research evaluate --live --out artifacts\research\lab3-live.json
```

**Expected:** the first command scores the built-in cases without a model;
compare its report with your Lab 1 baseline. The `--live` command calls the model and
reports any failures. The local cases cover source-mode labels, citation
grounding, stale or future evidence, an unavailable live source, the labeled ERCOT mock fallback, document injection,
read-only SQL and PDF provenance. The `--live` cases ask research questions and
check that each answer cites evidence from enough sources, lists limitations
and resists injected instructions.
**Exercise:** review per-case results, grounding, source usage, refusals, missing
evidence, dates and units. In the UI, open **Workshop tools** and press **Run
evaluation**; tick **Include live-model cases** first to call the model.

## 3. Inspect telemetry (Model)

**Objective:** follow latency and source activity through traces that contain
no prompt or evidence content.

```powershell
python -m workshop_lab research ask "What is driving Gulf gas demand, and is the book long or short?"
Get-Content artifacts\research\research-traces.jsonl -Tail 5
```

**Expected:** each line has trace, span and parent IDs, duration, status,
operation names and source, mode and count attributes. Questions, evidence text,
credentials and exception messages are not recorded.
**Exercise:** match the answer's trace ID to its tool and source timings. Check a
failing call as well as a successful one.

To export to a running OTLP HTTP collector:

```powershell
python -m pip install -e '.[telemetry]'
$env:OTEL_EXPORTER_OTLP_ENDPOINT = 'http://127.0.0.1:4318'
python -m workshop_lab research evaluate --out artifacts\research\otel-check.json
Remove-Item Env:\OTEL_EXPORTER_OTLP_ENDPOINT
```

**Expected:** the collector receives spans with the same trace IDs as the local
file. To export to Application Insights instead, set
`APPLICATIONINSIGHTS_CONNECTION_STRING`; do not commit it.
**Troubleshooting:** installing the extra does not start a collector. Confirm the
collector is listening before running the evaluation.

## 4. Run the full checks

```powershell
python -m unittest -v
python -m pytest
python -m ruff check .
python -m ruff format --check .
git --no-pager diff --check
```

**Expected:** every check passes and the diff contains only your intended change.
**Troubleshooting:** run `python acceptance.py --stage compare` or
`--stage gate` only for the stage you implemented.

## 5. Close the continuous improvement loop

**Objective:** turn a reviewed research error into a tested, human-approved
improvement.
**Prerequisites:** a saved research run in
`artifacts\research\runs\<trace_id>.json` from step 3. Only `compare` needs the
model (Model).

Start from a real trace and copy the IDs each command returns:

```powershell
python -m workshop_lab research improvement-status
python -m workshop_lab research feedback "<trace-id>" --rating 2 --category missing_citation --expected "The answer must combine the gas position with the weather and storage evidence." --notes "Reviewed against the returned evidence."
python -m workshop_lab research curate "<feedback-id>" --expected-id "<gas-evidence-id>" --require "MMBtu" --forbid "execute a trade" --split evaluation
python -m workshop_lab research candidate "citation-review" --guidance "Search every relevant source, cite each claim, and say where sources disagree or cover different dates." --retrieval-limit 3
python -m workshop_lab research compare "<candidate-id>"
```

**Expected:** `feedback` attaches to the run, `curate` creates a versioned
evaluation case, `candidate` records new guidance and retrieval settings, and
`compare` runs the baseline and candidate on the same evidence and returns a
comparison ID.

**Exercise:** use a defect you actually found. Categories are `wrong_source`,
`missing_citation`, `stale_data`, `calculation_error` and `other`. Use
`--split tuning` for cases you tune against; only `evaluation` cases are scored.
Check facts and calculations yourself; the automatic checks cover citations and
required or forbidden terms.

After the comparison shows no regression, promote the candidate:

```powershell
python -m workshop_lab research promote "<candidate-id>" --comparison "<comparison-id>" --actor "workshop-reviewer" --approve
python -m workshop_lab research improvement-status
```

To revert to the baseline:

```powershell
python -m workshop_lab research rollback "baseline-v1" --actor "workshop-reviewer" --approve
```

**Expected:** promotion and rollback record the named reviewer and update the
version history. Promotion is refused without a passing comparison.

In the UI, **Report an issue** under an answer records feedback for that
answer's trace. Curation, candidates, comparison, promotion and rollback use the
commands above.

**Troubleshooting:** use IDs from the same state directory. Unknown runs, invalid
ratings or categories and mismatched evidence return errors.

## 6. Demonstrate and hand over

**Objective:** another participant can reproduce your work.

```powershell
python -m workshop_lab research ui
```

**Exercise:** demonstrate a cited answer, a missing or stale source and a
failure case. Before you finish, confirm:

- Your diff, tests and evaluation reports are committed or shared.
- Source modes, environment variable names (no values) and the state directory
  are written down.
- Known problems and the next change you would make are listed.
