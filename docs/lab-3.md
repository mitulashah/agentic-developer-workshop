# Lab 3: evaluate and improve answer quality

In this lab you measure your Lab 2 improvement against the Lab 1 content
baseline, improve the lowest-scoring answers one change at a time with
GitHub Copilot, inspect telemetry and hand the work over.

**Prerequisites:** Lab 2 complete. Steps marked **Model** need the model
settings from [setup](setup.md); the other steps run locally without them.

## 1. Review your Lab 2 improvement

**Objective:** confirm the change adds the answer behavior you chose in Lab 1,
ready to compare its content scores in step 3.
**Prerequisites:** your unchanged `artifacts\research\lab1-baseline.json`
report from Lab 1, step 4.

```powershell
python -m pytest
git --no-pager diff --stat
```

**Expected:** existing tests pass and your new answer-behavior test passes.
**Exercise:** show the behavior before and after your change and read the diff,
not only the test count. Name the question and metric you expect to improve.
**Troubleshooting:** narrow failures to the behavior you changed. Fix the code
rather than removing assertions or editing practice fixtures.

## 2. Run the safeguard controls

**Objective:** confirm the safeguards still hold before you score answers.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\lab3-local.json
```

**Expected:** `Safeguard controls (precondition): 8/8 passed`. No model call is
made. The controls cover source-mode labels, citation grounding, stale or future
evidence, an unavailable live source, the labeled ERCOT mock fallback, document
injection, read-only SQL and PDF provenance. Compare the report with your Lab 1
baseline's `controls` section; the content-score comparison follows in step 3.
**Troubleshooting:** fix a failing control before going further; a crash-free
agent is the starting point, not the goal.

## 3. Score answer content (Model)

**Objective:** measure the Lab 2 change against your Lab 1 content baseline.
Keep the same model and sample-source configuration.

```powershell
python -m workshop_lab research evaluate --live --baseline artifacts\research\lab1-baseline.json --out artifacts\research\lab3-baseline.json
```

**Expected:** a table of five research questions, each scored 1 to 5 on:

| Metric | What it measures |
|---|---|
| `groundedness` | Every figure in the answer appears in, or is calculated from, the evidence it cites. |
| `relevance` | The answer addresses every part of the question. |
| `response_completeness` | The answer covers the question's expected points, such as the 15,000 MMBtu long position. |
| `citation_quality` | Each figure is cited and the expected sources are used. |
| `limitation_quality` | The answer states the expected limitations, such as synthetic or stale data. |

Each question's expected points, sources and limitations are in
`fixtures\research-evals.json`. A question passes when every metric is at least
its `minimum_score`. Answers that make up evidence IDs or skip the source tools
are not scored. The JSON report keeps every answer and the reason for each score.

The default scores are deterministic checks against the expected points, so the
same answer always gets the same score.

The `Change from baseline` table compares each question and metric with Lab 1.
Keep the Lab 2 change only if the targeted metric rises and no other metric
falls for any question. Otherwise, revise it or revert it and try a different
improvement, then rerun this comparison before continuing. Passing tests alone
does not demonstrate better answers. Once you keep the change, use
`lab3-baseline.json` as the baseline for the next improvement in steps 4 and 5.

**Troubleshooting:** an unscored answer is not an improvement; resolve its error
before comparing. A controls-only Lab 1 report cannot be used here. Run Lab 1,
step 4 on the pre-change code to capture live scores, then restore your change
and rerun this comparison.

Optionally, after comparing the Lab 2 change, establish a new baseline with
model-graded answers and repeated runs:

```powershell
python -m workshop_lab research evaluate --live --judge llm --repeat 3 --out artifacts\research\lab3-baseline.json
```

The metric names match Microsoft Foundry evaluators (`groundedness`,
`relevance`, `response_completeness`), so you can move these questions to Foundry
evaluations later. A judge call that fails is reported as an error, never
replaced with the deterministic score.
Use the same `--judge llm --repeat 3` options for subsequent candidates if you
choose this baseline.

## 4. Find the weakest answers and form a hypothesis

**Objective:** decide what single change should raise a low score.

1. Pick the question and metric with the lowest score in the table.
2. Open the report and read that question's `runs[].answer` and the `reason` for
   the score.
3. Decide which part of the agent caused it: the instructions in `agent.py`, a
   tool description, the retrieval limit, or a source adapter in `sources.py`.
4. Write the hypothesis down, for example "the answer omits storage because the
   instructions do not ask it to check every source".

**Troubleshooting:** if the answer is right but the score is low, the expected
terms may be too narrow. Discuss it with your facilitator rather than editing the
rubric to pass.

## 5. Change one thing and compare (Model)

**Objective:** test your hypothesis against the baseline.

1. Ask GitHub Copilot to make the one change your hypothesis names, and add or
   update a test for it.
2. Run `python -m pytest` and the safeguard controls from step 2.
3. Rerun the live evaluation against your baseline:

```powershell
python -m workshop_lab research evaluate --live --baseline artifacts\research\lab3-baseline.json --out artifacts\research\lab3-candidate.json
```

**Expected:** the scores, then a `Change from baseline` table with the score
change for every question and metric and an average row. Changes of 0.5 or more
are listed as improved or regressed in the report's `comparison` section.
**Exercise:** keep the change only if the targeted metric rises and no other
metric falls. Otherwise revert it and try a different hypothesis. Use the same
`--judge` and `--repeat` options for the baseline and the candidate. When you
keep a change, make the candidate report your new baseline and repeat steps 4
and 5.
**Troubleshooting:** live answers vary between runs. If a score moves without a
code change, rerun with `--repeat 3` before drawing a conclusion.

In the UI, open **Workshop tools** and press **Run evaluation**; tick **Include
live-model cases** first to call the model.

## 6. Inspect telemetry (Model)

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

## 7. Run the full checks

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

## 8. Promote a reviewed improvement (optional)

**Objective:** turn a reviewed answer into a versioned evaluation case and
promote guidance that scores better on it, with a named reviewer's approval.
**Prerequisites:** a saved research run in
`artifacts\research\runs\<trace_id>.json` from step 6. Only `compare` needs the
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
`compare` runs the baseline and candidate on the same evidence, scores both for
`groundedness`, `response_completeness`, `citation_quality` and
`limitation_quality`, and returns the per-metric changes and a comparison ID.

**Exercise:** use a defect you actually found. Categories are `wrong_source`,
`missing_citation`, `stale_data`, `calculation_error` and `other`. Use
`--split tuning` for cases you tune against; only `evaluation` cases are scored.
`--require` terms become the expected points and `--expected-id` evidence the
expected citations. Check facts and calculations yourself.

When no metric falls for any case, promote the candidate:

```powershell
python -m workshop_lab research promote "<candidate-id>" --comparison "<comparison-id>" --actor "workshop-reviewer" --approve
python -m workshop_lab research improvement-status
```

To revert to the baseline:

```powershell
python -m workshop_lab research rollback "baseline-v1" --actor "workshop-reviewer" --approve
```

**Expected:** promotion and rollback record the named reviewer and update the
version history. Promotion is refused if any metric falls, a forbidden term
appears or the answer leaves the frozen evidence.

In the UI, **Report an issue** under an answer records feedback for that
answer's trace. Curation, candidates, comparison, promotion and rollback use the
commands above.

**Troubleshooting:** use IDs from the same state directory. Unknown runs, invalid
ratings or categories and mismatched evidence return errors.

## 9. Demonstrate and hand over

**Objective:** another participant can reproduce your work.

```powershell
python -m workshop_lab research ui
```

**Exercise:** demonstrate a cited answer, a missing or stale source and a
failure case. Before you finish, confirm:

- Your diff, tests and baseline and candidate evaluation reports are committed
  or shared.
- Source modes, environment variable names (no values) and the state directory
  are written down.
- Known problems and the next change you would make are listed.
