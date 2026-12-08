# Lab 1: build a research baseline

In this lab you check which sources are ready, search each source, add a public
PDF, ask a cross-source question and save a local evaluation baseline. Complete
[setup](setup.md) before you start. Use only public or synthetic data.

## 1. Check the sources

**Objective:** see which sources are available and what their evidence looks like.
**Prerequisites:** setup complete.

```powershell
python -m workshop_lab research status
python -m workshop_lab research preflight
```

**Expected:** each source listed as simulated and available, and preflight
reporting your model settings.
**Troubleshooting:** if preflight reports missing settings, you can still do
steps 2 to 4; fix the settings using [setup](setup.md) before step 5.

## 2. Inspect SQL and ETRM evidence

**Objective:** compare results from the Snowflake and RightAngle sources.

```powershell
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research search rightangle "gas" --limit 3
```

**Expected:** a few synthetic results, each with a source ID, provider, mode,
citation, date and units.
**Exercise:** compare location, commodity, period and quantity across the two
sources. Note any records you cannot safely match. Both sources run fixed query
templates, so you cannot pass in your own SQL.
**Troubleshooting:** if a search returns nothing, try another term that appears
in the source. `--limit` accepts 1 to 10. Search matches words, not meaning.

## 3. Add a public PDF

**Objective:** search a PDF and check results against the original pages.
**Prerequisites:** the U.S. EIA
[Short-Term Energy Outlook](https://www.eia.gov/outlooks/steo/pdf/steo_full.pdf)
saved as `artifacts\research\steo_full.pdf`.

```powershell
New-Item -ItemType Directory -Force artifacts\research | Out-Null
Invoke-WebRequest https://www.eia.gov/outlooks/steo/pdf/steo_full.pdf -OutFile artifacts\research\steo_full.pdf
python -m workshop_lab research ingest artifacts\research\steo_full.pdf
python -m workshop_lab research search research "natural gas" --limit 3
```

**Expected:** ingestion reports the indexed content, and matches carry
`document://<hash>/steo_full.pdf#page=N&chunk=N` citations with the original
page numbers.
**Exercise:** open each cited page in the PDF and confirm the quoted text. Note
the publication date, the date you indexed it, and any tables or symbols that
did not extract cleanly. Search for a term that is not in the PDF.

In the UI (`python -m workshop_lab research ui`, then `http://127.0.0.1:8501`),
open **Sources**, choose a file under **Research PDFs** and press **Add PDF**.
Then select **Source**, enter **Search evidence** and press **Search**.

**Troubleshooting:** scanned (image-only) PDFs have no text to extract; there is
no OCR. Encrypted or damaged PDFs fail with an error. Limits are 20 MiB, 500
pages and 2,000 text chunks.

## 4. Read weather, financials and ERCOT separately

**Objective:** check dates and units for each source before combining them.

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

## 5. Ask a cross-source question

**Objective:** see the agent call source tools and cite its evidence.
**Prerequisites:** model settings from [setup](setup.md).

```powershell
python -m workshop_lab research ask "Compare Gulf gas position evidence with Houston weather and ERCOT demand. Cite the evidence, preserve units and explain dates, missing links and uncertainty."
python -m workshop_lab research ask "What can the public research and financial evidence support about energy demand, and what remains unverified?"
```

**Expected:** an answer with citations, evidence, limitations and the tools it called.
**Exercise:** check each cited ID against your search results from steps 2 to 4
and challenge one conclusion the evidence does not support. In the UI, enter
the question on the **Research** tab, read the cited evidence under the answer,
then open **Run details** for the trace ID and tool activity.
**Troubleshooting:** if the call fails, the command reports an error. Fix the
settings in [setup](setup.md) and retry.

## 6. Save a baseline and choose your improvement

**Objective:** record a baseline and pick one small improvement to build in
Labs 2 and 3.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\lab1-baseline.json
```

**Expected:** a saved local evaluation report. No model call is made.
**Exercise:** pick **one** improvement and agree the scope, tests and one
failure case before you edit any code:

- Fix a PDF page-citation or text-extraction edge case.
- Make a stale observation or mismatched reporting period explicit in the answer.
- Keep units intact and flag quantities from different sources that cannot be
  compared.
- Add one fixed read-only source query template with synthetic positive and
  negative cases.

**Troubleshooting:** if the change grows too large, pick a smaller case.
