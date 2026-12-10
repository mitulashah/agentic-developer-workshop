# Lab 3: evaluate and improve answer quality

In this lab you check the safeguards, review the answer-quality baseline you
saved in Lab 1, improve the lowest-scoring answers one change at a time with
GitHub Copilot, inspect telemetry and hand the work over.

**Prerequisites:** Lab 2 complete, and `artifacts\research\lab1-baseline.json`
with your notes on the weakest scores from
[Lab 1, step 4](lab-1.md#4-save-a-baseline-of-answer-quality). Steps marked
**Model** need the model settings from [setup](setup.md); the other steps run
locally without them.

## 1. Run the safeguard controls

**Objective:** confirm the safeguards still hold before you change the agent.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\lab3-local.json
```

**Expected:** `Safeguard controls (precondition): 8/8 passed`. No model call is
made. The controls cover source-mode labels, citation grounding, stale or future
evidence, an unavailable live source, the labeled ERCOT mock fallback, document
injection, read-only SQL and PDF provenance.
**Troubleshooting:** fix a failing control before going further; a crash-free
agent is the starting point, not the goal.

## 2. Review your baseline scores

**Objective:** understand how the Lab 1 baseline scores answer content.

Your baseline is `artifacts\research\lab1-baseline.json`. It scores five
research questions 1 to 5 on these metrics. Keep the same model and
sample-source configuration when comparing candidates.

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
are not scored. If any `--repeat` run fails, the question shows no score rather
than an average of the runs that worked. The questions always run against fresh
sample data, even if `.env`
switches a source to live; a run that returns other evidence is reported as
incompatible, not scored. The JSON report keeps every answer, each source's mode
and the reason for each score.

The default scores are deterministic checks against the expected points, so the
same answer always gets the same score. To have a model grade the answers as
well, and to average out run-to-run variation, install the optional evaluation
SDK and save the baseline again with these options (Model):

```powershell
python -m pip install -c requirements.lock -e ".[research,evaluation]"
python -m workshop_lab research evaluate --live --judge llm --repeat 3 --out artifacts\research\lab1-baseline.json
```

**Expected:** a `Content scores, judge (1-5):` table after the deterministic
one. If you do this, use the same options for every candidate in step 4.

The judge runs the `azure-ai-evaluation` SDK's `groundedness`, `relevance` and
`response_completeness` evaluators on your `LLM_*` model, which must accept
Chat Completions (`LLM_API=chat`) with a bearer key or Entra sign-in; it doesn't
support a custom key header (`LLM_API_KEY_HEADER`). It grades `response_completeness` only for
synthetic questions, whose expected points are the reference answer, so live-data
questions show `-` for it. `citation_quality` and `limitation_quality` have
deterministic scores only. A judge call that fails is reported as an error, never
replaced with the deterministic score.

**Troubleshooting:** if the command reports that `--judge llm` needs
`azure-ai-evaluation`, run the install command above. If the judge column reports
`The judge model rejected max_tokens`, your model is a reasoning model: add
`LLM_REASONING_MODEL=true` to `.env` and rerun. If it reports that the model
rejected reasoning-model parameters, set `LLM_REASONING_MODEL=false`. If the
judge column shows `filtered` and `judge blocked by provider content filter`, your
provider's safety filter refused the judge request, which includes the question,
or withheld its response.
The answer keeps its deterministic scores and has no judge scores; don't change
the question or the filter to get past it.

## 3. Find the weakest answers and form a hypothesis

**Objective:** decide what single change should raise a low score.

1. Start from the lowest score in your Lab 1 notes, as question and metric.
2. Open the report and read that question's `runs[].answer` and the `reason` for
   the score.
3. Decide which part of the agent caused it: the instructions in
   `src/workshop_lab/prompts/research/instructions.md`, the tool description in
   `tool-description.md` beside it, the retrieval limit, or a source adapter in
   `sources.py`.
4. Write the hypothesis down, for example "the answer omits storage because the
   instructions do not ask it to check every source".

**Troubleshooting:** if the answer is right but the score is low, the expected
terms may be too narrow. Discuss it with your facilitator rather than editing the
rubric to pass.

## 4. Change one thing and compare (Model)

**Objective:** test your hypothesis against the baseline.

1. Ask GitHub Copilot to make the one change your hypothesis names, and add or
   update a test for it.
2. Run `python -m pytest` and the safeguard controls from step 1.
3. Rerun the live evaluation against your baseline:

```powershell
python -m workshop_lab research evaluate --live --baseline artifacts\research\lab1-baseline.json --out artifacts\research\lab3-candidate.json
```

**Expected:** the scores, then a `Change from baseline` table with the score
change for every question and metric and an average row. Changes of 0.5 or more
are listed as improved or regressed in the report's `comparison` section.
**Exercise:** keep the change only if the targeted metric rises and no other
metric falls for any question. Otherwise revert the change and try a different
hypothesis. Unscored answers are not improvements; resolve their errors before
comparing. Questions whose sources ran in different modes in the two reports are
listed under `Not compared (source modes changed)`. Use the same
`--judge` and `--repeat` options for the baseline and the candidate. Judge
scores are compared only when both reports used the same judge and SDK version;
otherwise the report says `Judge scores not compared` and you save a new
baseline. When you
keep a change, make the candidate report your new baseline and repeat steps 3
and 4.
**Troubleshooting:** live answers vary between runs. If a score moves without a
code change, rerun with `--repeat 3` before drawing a conclusion. If the command
reports that the baseline uses a different scoring version, the evaluation cases
changed after you saved it: save the Lab 1 baseline again with the same options,
then rerun the comparison.

In the UI, open **Workshop tools** and press **Run evaluation**; tick **Include
live-model cases** first to call the model.

## 5. Inspect telemetry (Model)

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
python -m pip install -c requirements.lock -e '.[telemetry]'
$env:OTEL_EXPORTER_OTLP_ENDPOINT = 'http://127.0.0.1:4318'
python -m workshop_lab research evaluate --out artifacts\research\otel-check.json
Remove-Item Env:\OTEL_EXPORTER_OTLP_ENDPOINT
```

**Expected:** the collector receives spans with the same trace IDs as the local
file. To export to Application Insights instead, set
`APPLICATIONINSIGHTS_CONNECTION_STRING`; do not commit it.
**Troubleshooting:** installing the extra does not start a collector. Confirm the
collector is listening before running the evaluation.

## 6. Run the full checks

```powershell
python -m unittest -v
python -m pytest
python -m ruff check .
python -m ruff format --check .
git --no-pager diff --check
```

**Expected:** every check passes and the diff contains only your intended change.
**Troubleshooting:** also run `python acceptance.py --stage compare` to confirm
your Lab 2 work still passes.

## 7. Promote a reviewed improvement (optional)

**Objective:** turn a reviewed answer into a versioned evaluation case and
promote guidance that scores better on it, with a named reviewer's approval.
**Prerequisites:** a saved research run in
`artifacts\research\runs\<trace_id>.json` from step 5. Only `compare` needs the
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

## 8. Demonstrate and hand over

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
