# Lab 1: build a research baseline

In this lab you check which sources are ready, search each source, add a public
PDF, ask a cross-source question and save a local evaluation baseline. Complete
[setup](setup.md) before you start. Use only public or synthetic data.

## 1. Check source and model readiness

**Objective:** see which sources are available and whether the model is configured.
**Prerequisites:** the `dev,ui,research` extras installed and a separate state folder.

```powershell
python -m workshop_lab research status --state-dir artifacts\research
python -m workshop_lab research preflight
python -m workshop_lab research evaluate --out artifacts\research\lab1.json
```

**Expected:** a list of simulated sources and a local evaluation report.
Preflight may report missing model settings. You can still do the source steps.
**Troubleshooting:** a passing local evaluation does not mean the model is
configured. Fix model settings using [setup](setup.md) before step 5.

## 2. Inspect SQL and ETRM evidence

**Objective:** compare results from the Snowflake and RightAngle sources.
**Prerequisites:** Snowflake and RightAngle in simulated mode (the default).

```powershell
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research search rightangle "gas" --limit 3
```

**Expected:** a few synthetic results, each with a source ID, citation, date and units.
**Exercise:** compare location, commodity, period and quantity across the two
sources. Note any records you cannot safely match. Both sources run fixed query
templates, so you cannot pass in your own SQL.
**Troubleshooting:** if a search returns nothing, try another term such as
"gas". Live mode needs approved read-only credentials.

## 3. Add a public PDF

**Objective:** search a PDF and check results against the original pages.
**Prerequisites:** a public, text-based PDF saved as
`artifacts\research\public-report.pdf` that you are allowed to reuse.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "natural gas" --limit 3
```

**Expected:** the PDF is indexed and matches include document and page citations.
**Exercise:** open the cited page and confirm the quoted text. Record the
publication date and the date you indexed it, and note any tables or symbols
that did not extract cleanly. Search for a term that is not in the PDF.
**Troubleshooting:** image-only (scanned) PDFs have no text to extract. Encrypted
or unsupported PDFs fail with an error.

## 4. Read weather, financials and ERCOT separately

**Objective:** check dates and units for each source before combining them.
**Prerequisites:** default simulated modes.

```powershell
python -m workshop_lab research search weather "Houston" --limit 3
python -m workshop_lab research search financials "energy" --limit 3
python -m workshop_lab research search ercot "demand" --limit 3
```

**Expected:** dated synthetic observations for each source.
**Exercise:** build a small table with source, provider, mode, observation or
filing period, retrieval date, location, units and limitations. Keep MW, MWh,
MMBtu and dollars separate.
**Troubleshooting:** the retrieval date does not change when a record was
observed. The weather, ERCOT and operational sample data is dated January 14,
2027, 14:00 UTC, and the sample financial disclosure is dated September 30, 2026.
Do not assume sources share the same date or location.

## 5. Ask a cross-source question

**Objective:** see the agent call source tools and cite its evidence.
**Prerequisites:** a configured Chat Completions endpoint, model and key from
[setup](setup.md).

```powershell
python -m workshop_lab research ask "Compare Gulf gas position evidence with Houston weather and ERCOT demand. Cite the evidence, preserve units and explain dates, missing links and uncertainty."
python -m workshop_lab research ask "What can the public research and financial evidence support about energy demand, and what remains unverified?"
```

**Expected:** an answer with citations, evidence, limitations and the tools it called.
**Exercise:** check each cited ID against your search results from steps 2-4 and
challenge one conclusion the evidence does not support.
**Troubleshooting:** if the model is not configured or the call fails, the
command reports an error. Fix the settings in [setup](setup.md) and retry.

## 6. Choose your research improvement

**Objective:** pick one small improvement to build in Labs 2 and 3.
**Prerequisites:** steps 1-4 complete.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\lab1-baseline.json
git --no-pager diff --stat
```

**Expected:** a saved baseline report and a clean or understood diff.
**Exercise:** read the [research change brief](task-briefs.md#research-change)
and pick one improvement: page citations, freshness, unit comparability or a new
fixed query template. Agree the scope, the tests and one failure case before you
edit any code.
**Troubleshooting:** leave the Lab 2 comparison and gate exercises until Lab 2.
