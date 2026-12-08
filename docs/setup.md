# Setup: inspect sources before asking the agent

## 1. Install an isolated local environment

**Objective:** make source inspection and local checks runnable.
**Prerequisites:** repository checkout, PowerShell, Python 3.11–3.14, network
access to approved package feeds. Use Python 3.12 when possible.

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,ui,research]'
Copy-Item .env.example .env
python -m workshop_lab research --help
python -m workshop_lab research status --state-dir artifacts\research
```

**Expected:** command help and source availability without an LLM call.
The research extra installs `pypdf`; the UI extra installs Streamlit.
The install above is the workshop setup, not a claim that the dependency lock is
already refreshed or that a frozen install has been verified. Use a constraints
lock only after the dependency owner regenerates and checks it against these
extras.

**Troubleshooting:** if PowerShell activation fails, replace `python` with
`.\.venv\Scripts\python.exe`; do not change machine-wide execution policy.
If installation fails, record Python/package versions and the error, not keys.

## 2. Inspect independent source modes

**Objective:** distinguish demo evidence from configured integrations.
**Prerequisites:** installed environment. Defaults are simulated; these `.env`
settings make that explicit:

```dotenv
RESEARCH_RESEARCH_MODE=simulated
RESEARCH_SNOWFLAKE_MODE=simulated
RESEARCH_RIGHTANGLE_MODE=simulated
RESEARCH_WEATHER_MODE=simulated
RESEARCH_FINANCIALS_MODE=simulated
RESEARCH_ERCOT_MODE=simulated
```

```powershell
python -m workshop_lab research status
python -m workshop_lab research search research "gas" --limit 3
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research search rightangle "gas" --limit 3
python -m workshop_lab research search weather "Houston" --limit 3
python -m workshop_lab research search financials "energy" --limit 3
python -m workshop_lab research search ercot "demand" --limit 3
```

**Expected:** nonempty results identify source/provider/mode and cited observations.
The `research` library starts empty until ingestion; its empty result is expected.
No model credentials are needed for search. Queries select fixed connector
templates or lexical research results, not arbitrary SQL or ETRM actions.
**Exercise:** record one observation date, retrieval date, citation and unit per
source. Flag stale or unmatched periods rather than presenting them as current.
**Troubleshooting:** an empty result is not evidence of no market risk. Try a
supported term, inspect source status and preserve unavailable/error outcomes.
CLI `--limit` is 1–10; queries are at most 1,000 characters. Local lexical
retrieval matches normalized terms, not semantic embeddings.

## 3. Configure the real model

**Objective:** observe a genuine tool-using agent call.
**Prerequisites:** approved endpoint, deployed model supporting tools and
structured output, valid key and permission to send public/synthetic content.

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

```powershell
python -m workshop_lab research preflight
python -m workshop_lab research ask "Summarize Gulf gas positions with weather context; cite evidence and identify freshness limits."
```

**Expected:** preflight reports configuration readiness; it is not proof of an
inference call. Successful ask exposes answer, evidence IDs, source status and
tool activity. The configured adapter is Chat Completions, not a silent Responses
API substitution. Inference failure must remain explicit.
**Troubleshooting:** check `/v1/` base URL, model/deployment name, tool/schema
support, authorization and quotas. Do not use a Foundry project URL or append
`chat/completions` to the configured base. Never paste keys into reports or git.
Mark live-model verification **not run** until a real successful call is observed.

## 4. Ingest a public text PDF

**Objective:** retrieve page-cited local research.
**Prerequisites:** a legally reusable public, text-based PDF saved as
`artifacts\research\public-report.pdf`; no confidential upload.

```powershell
python -m workshop_lab research ingest artifacts\research\public-report.pdf
python -m workshop_lab research search research "natural gas" --limit 3
```

**Expected:** ingestion reports indexed content; matching extracted text carries
`document://<hash>/<filename>#page=N&chunk=N` citations. Original PDF page numbers
are retained even when blank pages are skipped. Choose a term actually present
in your PDF. `documents.sqlite` stores the index, separate from `research.sqlite`
source analytics.
**Exercise:** compare each cited page with the original, including extraction
date and document publication period. Record missing tables or symbols.
**Troubleshooting:** install `research` for `pypdf`; encrypted, corrupted or
image-only files may not yield usable text. There is no OCR, vector index,
layout-perfect table extraction or automatic proof of freshness. The document
timestamp represents ingestion/extraction, not verified publication time; read
the original PDF for its reporting period. Limits are 20 MiB, 500 pages and 2,000
text chunks. Use another public text PDF rather than inventing missing content.

## 5. Opt into a live source, one at a time

**Objective:** test a read-only integration without obscuring demo results.
**Prerequisites:** permitted public endpoint or authorized read-only account;
inspect adapter configuration and supported templates first.

```powershell
python -m pip install -e '.[snowflake]'
$env:RESEARCH_SNOWFLAKE_MODE = 'live'
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
Remove-Item Env:\RESEARCH_SNOWFLAKE_MODE
```

**Expected:** either genuine live-mode evidence from a configured adapter or an
explicit unavailable/configuration error. A public checkout has no production
Snowflake or RightAngle credentials. Do not call this step verified unless the
actual source call succeeds. Set `RESEARCH_<SOURCE>_MODE=live` for other sources
only after reviewing their required configuration:

| Source | Actual live configuration and boundary |
|---|---|
| `research` | Local document index, not a hosted research service; ingest public text first. Its mode label is not evidence of model/API inference. |
| `snowflake` | `RESEARCH_SNOWFLAKE_ACCOUNT`, `_USER`, `_PASSWORD`, `_WAREHOUSE`, `_DATABASE`, `_SCHEMA`, `_ROLE` (each with the full `RESEARCH_SNOWFLAKE` prefix). Approved read-only view `RESEARCH_ANALYTICS`: `id`, `observed_at`, `text`, `units`. Adapter uses bound terms/limit and fixed SELECT. |
| `rightangle` | `RESEARCH_RIGHTANGLE_ENDPOINT`, `RESEARCH_RIGHTANGLE_TOKEN`; operator-approved fixed HTTPS GET adapter returning `{"records": [...]}`. Each record has `id`, timezone-aware `observed_at`, `text`, `units` and optional `record`. This is not a universal RightAngle API. |
| `weather` | `RESEARCH_WEATHER_LATITUDE`, `RESEARCH_WEATHER_LONGITUDE`; fixed public Open-Meteo forecast endpoint, current temperature/precipitation/wind for the configured location, UTC. Query text does not reconfigure geography. |
| `financials` | `RESEARCH_FINANCIALS_CIK`, `RESEARCH_FINANCIALS_USER_AGENT` (organization and contact email); SEC companyfacts endpoint. Observation is the matched filing date, not a live quote. |
| `ercot` | **Live unavailable:** no documented credential-aware endpoint is implemented. Explicit live mode must fail; use simulated mode deliberately for the lab. |

A public service may still require a user agent, authentication, entitlement or
rate-limit compliance. Source status validates configuration but does not itself
prove network connectivity.

For the public-weather adapter only:

```powershell
$env:RESEARCH_WEATHER_MODE = 'live'
$env:RESEARCH_WEATHER_LATITUDE = '29.76'
$env:RESEARCH_WEATHER_LONGITUDE = '-95.37'
python -m workshop_lab research search weather "temperature" --limit 1
Remove-Item Env:\RESEARCH_WEATHER_MODE, Env:\RESEARCH_WEATHER_LATITUDE, Env:\RESEARCH_WEATHER_LONGITUDE
```

**Recorded verification:** a genuine Open-Meteo source request with these
coordinates returned live-labelled evidence observed December 8, 2026, 07:30 UTC.
This is a dated local **public-source smoke**, not model inference or Azure
deployment verification and not a guarantee of future service availability.
Other enterprise/cloud sources remain unverified unless separately observed.

**Troubleshooting:** installing a connector is not provisioning access. Avoid
arbitrary SQL, DDL/DML, private account data and secret logging. RightAngle naming
does not promise a universal vendor API. Return to explicit simulated mode for
the guided synthetic lab; never silently fall back from requested live mode.

## 6. Save checks and launch local interfaces

**Objective:** collect reproducible evidence independently of cloud hosting.
**Prerequisites:** source inspection completed; configured model only for ask or
live evaluation.

```powershell
python -m workshop_lab research evaluate --out artifacts\research\baseline.json
python -m workshop_lab research evaluate --live --out artifacts\research\live.json
python -m workshop_lab research ui --state-dir artifacts\research
```

**Expected:** default evaluation is local/control evidence; `--live` attempts real
inference and must surface failures. UI readiness is not model readiness.
**Troubleshooting:** skip the live command when credentials are unavailable and
record **not run**, not PASS. Follow [UI](ui.md) and [Lab 4](lab-4-optional.md)
for interface/hosting details. Research artifacts stay under
`artifacts\research`; never reset or reuse compatibility SQLite state.

## Optional: contract comparison

```powershell
python -m pip install -c requirements.lock -e '.[contracts]'
python -m workshop_lab contracts evaluate
```

**Expected:** 4 of 4 cases pass with local extraction. Azure settings for
[Lab 6](lab-6-optional.md) are listed, commented out, in `.env.example`.

## Optional: finance analysis

```powershell
python -m pip install -c requirements.lock -e '.[finance]'
python -m workshop_lab finance evaluate
```

**Expected:** 4 of 4 cases pass with the sample workbooks. Power BI, Foundry IQ
and Foundry agent settings for [Lab 8](lab-8-optional.md) are listed, commented
out, in `.env.example`.
