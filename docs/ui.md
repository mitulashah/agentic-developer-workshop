# Local UI: inspect research before trusting an answer

## 1. Launch the research interface

**Objective:** browse sources and evidence locally.
**Prerequisites:** [setup](setup.md), installed UI extra; model settings only for
Ask. Use public/synthetic inputs.

```powershell
python -m workshop_lab research status
python -m workshop_lab research ui --state-dir artifacts\research
```

**Expected:** Streamlit launches at `http://127.0.0.1:8501` by default and prints
its URL. `research ui --port 8502` selects another local port. Open that URL;
do not expose the unauthenticated lab UI publicly.
**Exercise:** inspect **Sources & freshness** before using **Research chat**.
The page title is **Trading Analytics & Research**. The other tabs are
**PDF library**, **Evaluations** and **Improvement**.
**Troubleshooting:** missing Streamlit requires `python -m pip install -e '.[ui]'`.
If the port is occupied, stop only your own process or follow launcher guidance.
Starting a browser server does not prove source access or model readiness.

## 2. Search, ingest and ask

**Objective:** verify the same backend evidence used by the CLI.
**Prerequisites:** running UI, a public text PDF if ingesting, model configured
only for answer generation.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research ask "Compare gas evidence with weather and ERCOT; cite sources and limitations."
```

**Expected:** the UI and CLI share research state/source contracts. Source
inspection remains useful without model credentials; Ask must not silently use an
offline answer. **Exercise:** select **Source**, enter **Search evidence** and
press **Search source**. In **PDF library**, use **Research PDF** and **Ingest and
index PDF**. In **Research chat**, enter **Ask a research question**, then
inspect **Citations and evidence** and **Run and tool activity**. Check
provider/mode, observation/retrieval times, age/future-clock warnings, trace ID and
limitations against original pages. **Run evaluation** defaults to controls;
**Run live-model evaluation** is explicit.
The source table shows provider, mode and availability; unavailable sources
include concise errors, not verbose backend details for available sources.
**Troubleshooting:** missing model settings disable chat/live evaluation only;
the chat reports **Chat unavailable: missing LLM_ENDPOINT, LLM_MODEL, LLM_API_KEY.**
when all three are absent. Source search, PDF ingestion and control evaluation
remain available. No control grants
operational-system write permission. Empty PDF text may mean image-only content;
there is no OCR. Unsupported or unavailable source results must remain visible.

## 3. Review continuous improvement

**Objective:** keep feedback and promotion tied to explicit evidence and a human
decision. **Prerequisites:** a persisted research run; model credentials only for
real comparison. Follow the full [Lab 3 loop](lab-3.md#5-close-the-continuous-improvement-loop).

```powershell
python -m workshop_lab research improvement-status
python -m workshop_lab research improvement-export --out artifacts\research\improvement-export.json
```

**Expected:** the **Improvement** view works with the same stored runs, feedback,
curated evaluation/tuning cases, candidate/comparison IDs and version history as
the CLI. **Exercise:** inspect a trace before recording feedback; review frozen
evidence and genuine comparison results before an explicit human promotion.
Use **Record feedback** / **Save feedback**, **Curate regression expectations** /
**Save curated case**, **Prepare candidate** / **Save candidate**, then **Compare
and review** / **Compare candidate**. In **Promote or roll back**, the named actor
and explicit approval checkbox are required for **Promote candidate** or **Roll
back configuration**. Inspect **Runs, active configuration and improvement
history**, then **Prepare history export** / **Download improvement history**.
**Troubleshooting:** feedback is not automatic truth, tuning is not held-out
evaluation, and citation/term checks are not factual/calculation certification.
Missing model settings disable **Compare candidate** only here; a stored
previously qualifying genuine comparison may still be reviewed for promotion.
Missing/failed comparison never qualifies a candidate. Typed actor attribution is
not authentication. No UI action
grants trading permission or edits source code autonomously.

## 4. Keep legacy views separate

**Objective:** avoid mistaking the compatibility UI for research.
**Prerequisites:** understanding that the earlier application is preserved.

```powershell
python -m workshop_lab ui
```

**Expected:** the separate legacy Positions/Human approval/Submissions interface,
not the research UI. Do not use it as a required step in this lab.
**Exercise:** identify why its explicit human-authorized mocked nomination flow
is unrelated to read-only research answers.
**Troubleshooting:** preserve legacy controls, state and model configuration;
never point research at legacy SQLite files. No visual-polishing work is required.

## 5. Contract comparison app (optional)

The contract comparison app from [Lab 5](lab-5-optional.md) is a separate
Streamlit app: `python -m workshop_lab contracts ui` serves it on
`http://127.0.0.1:8502`. It has **Compare** and **Evaluations** tabs and does
not share state with the research UI.

## 6. Finance analysis app (optional)

The finance analysis app from [Lab 7](lab-7-optional.md) is another separate
Streamlit app: `python -m workshop_lab finance ui` serves it on
`http://127.0.0.1:8503`. It has **Analyze**, **Knowledge base** and
**Evaluations** tabs. **Analyze** shows data issues, findings and a figures
table with formulas and source cells; **Trace a figure** follows one figure
back to its inputs.
