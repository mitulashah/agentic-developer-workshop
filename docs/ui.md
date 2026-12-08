# Local UI

The research UI is a local Streamlit app for searching sources, ingesting PDFs,
asking questions and reviewing evaluations. It uses the same data and settings
as the CLI.

## 1. Launch the research UI

**Prerequisites:** [setup](setup.md) complete with the `ui` extra installed.
Model settings are needed only for **Research chat**.

```powershell
python -m workshop_lab research status
python -m workshop_lab research ui --state-dir artifacts\research
```

**Expected:** Streamlit starts at `http://127.0.0.1:8501` and prints the URL.
Use `research ui --port 8502` to pick another port. The page title is
**Trading Analytics & Research**, with the tabs **Research chat**, **Sources &
freshness**, **PDF library**, **Evaluations** and **Improvement**.

**Exercise:** review **Sources & freshness** before using **Research chat**.

**Troubleshooting:** if Streamlit is missing, run
`python -m pip install -e '.[ui]'`. If the port is in use, pass `--port` with a
free port. The UI listens on your machine only.

## 2. Search, ingest and ask

**Prerequisites:** the UI is running. A public text PDF is needed for ingestion
and model settings for answers.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research ask "Compare gas evidence with weather and ERCOT; cite sources and limitations."
```

**Expected:** the UI shows the same results as these CLI commands.

**Exercise:**

1. In **Sources & freshness**, select **Source**, enter **Search evidence** and
   press **Search source**.
2. In **PDF library**, choose a **Research PDF** and press **Ingest and index
   PDF**.
3. In **Research chat**, enter **Ask a research question**, then open
   **Citations and evidence** and **Run and tool activity**.
4. Check the provider, mode, observation and retrieval times, age warnings,
   trace ID and limitations against the original pages.
5. In **Evaluations**, press **Run evaluation** for local checks. Tick **Run
   live-model evaluation** first to call the model.

**Troubleshooting:** without model settings the chat shows **Chat unavailable:
missing LLM_ENDPOINT, LLM_MODEL, LLM_API_KEY.** and the live evaluation is
disabled. Source search, PDF ingestion and local evaluation still work. A PDF
with no extracted text may be scanned images; there is no OCR. Unavailable
sources are listed with a short error.

## 3. Review improvements

**Prerequisites:** at least one saved research run. Model settings are needed to
compare a candidate. See the full [Lab 3 loop](lab-3.md#5-close-the-continuous-improvement-loop).

```powershell
python -m workshop_lab research improvement-status
python -m workshop_lab research improvement-export --out artifacts\research\improvement-export.json
```

**Expected:** the **Improvement** tab shows the same runs, feedback, evaluation
and tuning cases, candidates, comparisons and version history as the CLI.

**Exercise:** work through the tab in order:

1. **Record feedback**, then **Save feedback**.
2. **Curate regression expectations**, then **Save curated case**.
3. **Prepare candidate**, then **Save candidate**.
4. **Compare and review**, then **Compare candidate**.
5. In **Promote or roll back**, enter your name and tick the approval box, then
   press **Promote candidate** or **Roll back configuration**.
6. Review **Runs, active configuration and improvement history**, then **Prepare
   history export** and **Download improvement history**.

**Troubleshooting:** without model settings, **Compare candidate** is disabled,
but you can still review and promote a saved comparison. A candidate can be
promoted only after a successful comparison with no regressions.

## 4. Contract comparison app (optional)

The contract comparison app from [Lab 5](lab-5-optional.md) is a separate
Streamlit app: `python -m workshop_lab contracts ui` serves it on
`http://127.0.0.1:8502`. It has **Compare** and **Evaluations** tabs and does
not share state with the research UI.

## 5. Finance analysis app (optional)

The finance analysis app from [Lab 7](lab-7-optional.md) is another separate
Streamlit app: `python -m workshop_lab finance ui` serves it on
`http://127.0.0.1:8503`. It has **Analyze**, **Knowledge base** and
**Evaluations** tabs. **Analyze** shows data issues, findings and a figures
table with formulas and source cells; **Trace a figure** follows one figure
back to its inputs.
