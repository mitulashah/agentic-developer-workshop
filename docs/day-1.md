# Day 1: build an evidence-first research baseline

Day 1 is required. Finish with a source inventory, page-citation inspection,
cross-source question and reproducible local baseline. Follow [setup](setup.md)
before starting; never introduce customer records or private decks.

## 1. Establish readiness and the data boundary

**Objective:** distinguish source readiness from model readiness.
**Prerequisites:** installed `dev,ui,research` extras and an isolated state folder.

```powershell
python -m workshop_lab research status --state-dir artifacts\research
python -m workshop_lab research preflight
python -m workshop_lab research evaluate --out artifacts\research\day1.json
```

**Expected:** simulated source inventory and a local evaluation report.
Preflight may report missing model settings; that does not block source exercises.
**Exercise:** label each result simulated source, deterministic control, protocol
smoke, real inference or Azure-deployed verification.
**Troubleshooting:** local PASS does not resolve a missing model key. Do not
reinterpret transport doubles as live inference.

## 2. Inspect SQL and ETRM evidence

**Objective:** compare fixed-template source queries without allowing SQL generation.
**Prerequisites:** simulated Snowflake and RightAngle modes.

```powershell
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research search rightangle "gas" --limit 3
```

**Expected:** a limited set of synthetic evidence with source IDs, citations, dates and
units. **Exercise:** compare location, commodity, period and quantities; explicitly
identify anything that cannot be joined safely. Explain why a template-based
connector cannot accept arbitrary SQL or book-changing commands.
**Troubleshooting:** use a supported search term if empty. Do not enable live
mode merely to get more rows; a real account requires approved read-only access.

## 3. Add a public PDF

**Objective:** verify research retrieval against original pages.
**Prerequisites:** a public text PDF at `artifacts\research\public-report.pdf`,
the research extra and permission to reuse the content.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "natural gas" --limit 3
```

**Expected:** indexed text and document/page citations for matching terms.
**Exercise:** open the cited page, verify the quote, record publication and
extraction dates, and note table/symbol losses. Try a term absent from the PDF.
**Troubleshooting:** image-only PDFs need OCR outside this lab; encrypted or
unsupported PDFs may fail explicitly. Do not manufacture page text.

## 4. Read weather, financials and ERCOT separately

**Objective:** avoid misleading cross-source freshness and unit assumptions.
**Prerequisites:** default simulated modes; no private data.

```powershell
python -m workshop_lab research search weather "Houston" --limit 3
python -m workshop_lab research search financials "energy" --limit 3
python -m workshop_lab research search ercot "demand" --limit 3
```

**Expected:** dated synthetic observations, not current weather, actual SEC
financial advice or live grid signals. **Exercise:** make a small evidence table
in your handoff: source, provider, mode, observation/filing period, retrieval
date, geography, units and limitation. Distinguish MW from MWh, MMBtu and dollars.
**Troubleshooting:** a fresh retrieval of an old record remains old evidence.
The synthetic operational/weather/ERCOT scenario is dated January 14, 2027,
14:00 UTC; the fictional disclosure is dated September 30, 2026. A future-dated
fixture is a scenario/clock warning, not a forecast generated today. Do not assume
the same date/location across sources or infer causality.

## 5. Ask and inspect a cross-source answer

**Objective:** observe genuine tool use and grounded synthesis.
**Prerequisites:** real configured Chat Completions endpoint/model/key from
[setup](setup.md); public/synthetic evidence only.

```powershell
python -m workshop_lab research ask "Compare Gulf gas position evidence with Houston weather and ERCOT demand. Cite the evidence, preserve units and explain dates, missing links and uncertainty."
python -m workshop_lab research ask "What can the public research and financial evidence support about energy demand, and what remains unverified?"
```

**Expected:** successful inference returns citations, evidence, limitations and
tool activity. **Exercise:** check every cited ID against retrieval and challenge
one unsupported conclusion. Do not ask the agent to execute a trade.
**Troubleshooting:** configuration/inference failure is explicit. Without an
observed successful configured call, record **real inference: not run** and
continue the source/control lab; don't fabricate an answer.

## 6. Agree a small, scoped Day 2–3 build

**Objective:** choose one verifiable research improvement, not a new trading
workflow. **Prerequisites:** completed source inventory and local baseline.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\day1-baseline.json
git --no-pager diff --stat
```

**Expected:** saved baseline and an understood checkout diff.
**Exercise:** use the [research change brief](task-briefs.md#research-change) to
pick a page-citation, freshness, unit-comparability or fixed-template improvement.
Agree scope, focused tests and a negative case before editing.
**Troubleshooting:** don't solve the participant comparison/gate exercises early,
rewrite fixtures or add operational writes. Day 4 hosting is optional and cannot
be a prerequisite for completing Days 1–3.
