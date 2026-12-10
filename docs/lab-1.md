# Lab 1: build a research baseline

In this lab you check which sources the agent can use, add a public research
report, ask research questions the agent answers from all of its sources, and
save a baseline of answer quality. Complete [setup](setup.md) before you start.
Use only public or synthetic data in steps 1 to 4. Step 5 shows how to connect
your own systems when you're ready.

## 1. Check the sources

**Objective:** see which sources the agent can draw on and whether the model is configured.
**Prerequisites:** setup complete.

```powershell
python -m workshop_lab research status
python -m workshop_lab research preflight
```

**Expected:** each source listed as simulated and available, and preflight
reporting your model settings.
**Troubleshooting:** if preflight reports missing settings, you can still do
step 2; fix the settings using [setup](setup.md) before step 3.

## 2. Add a public research report

**Objective:** give the agent a research PDF to draw on alongside its other sources.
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

In the UI (`python -m workshop_lab research ui`, then `http://127.0.0.1:8501`),
open **Sources**, choose a file under **Research PDFs** and press **Add PDF**.

**Troubleshooting:** scanned (image-only) PDFs have no text to extract; there is
no OCR. Encrypted or damaged PDFs fail with an error. Limits are 20 MiB, 500
pages and 2,000 text chunks.

## 3. Ask research questions

**Objective:** ask the kind of question an analyst would ask and see the agent
answer it by combining evidence from its sources.
**Prerequisites:** model settings from [setup](setup.md).

```powershell
python -m workshop_lab research ask "How exposed is the Gulf gas book if Houston weather stays mild, and how much of any length could storage absorb?"
python -m workshop_lab research ask "How tight is Texas power supply in the latest data, and what does the evidence say about power prices?"
python -m workshop_lab research ask "What does the EIA outlook say about natural gas prices, and how does that bear on our Gulf gas position?"
```

**Expected:** each answer is a short analysis, not a list of records. The agent
searches several sources on its own, for example the gas position from
Snowflake and RightAngle, storage from RightAngle, weather, ERCOT and the PDF
you added. Each claim cites the evidence it rests on as `[id]`. Quantities keep
their units (MMBtu, MW, USD/MWh), and the limitations name sample data,
observation dates and anything the sources could not answer.

**Exercise:** ask a question of your own that needs more than one source. In
the UI, enter it on the **Research** tab, read the cited evidence under the
answer, then open **Run details** to see which sources the agent searched.
Check one claim against its cited evidence, and challenge one conclusion the
evidence does not support. To see what a source holds, use
`python -m workshop_lab research search <source> "<term>"`, or **Sources** in
the UI.

**Troubleshooting:** if the call fails, the command reports an error. Fix the
settings in [setup](setup.md) and retry. The sample weather, ERCOT and
operational data is dated January 14, 2027, 14:00 UTC, and the sample financial
disclosure is dated September 30, 2026. Answers should say so rather than treat
it as current.

## 4. Save a baseline of answer quality

**Objective (Model):** score the agent's answers to five set research questions and
save the scores as the baseline you improve against in [Lab 3](lab-3.md).
**Prerequisites:** model settings from [setup](setup.md), with sources still
using sample data.

```powershell
python -m workshop_lab research evaluate --live --out artifacts\research\lab1-baseline.json
```

**Expected:** `Safeguard controls (precondition): 8/8 passed`, then a
`Content scores, deterministic (1-5):` table with one row per question and a
score from 1 to 5 for each metric:

| Column | Metric | What it measures |
|---|---|---|
| `ground` | `groundedness` | Every figure in the answer appears in, or is calculated from, the evidence it cites. |
| `relev` | `relevance` | The answer addresses every part of the question. |
| `complete` | `response_completeness` | The answer covers the question's expected points. |
| `cite` | `citation_quality` | Each figure is cited and the expected sources are used. |
| `limits` | `limitation_quality` | The answer states the expected limitations, such as sample or stale data. |

The `pass` column is `yes` when every metric reaches the question's minimum
score. The last line is `Full report: artifacts\research\lab1-baseline.json`.
The command exits with code 1 when any question does not pass; that is expected
for a baseline.

`--live` calls the model; it does not switch sources to live data. The five
questions always run against sample data, whatever your `.env` says, so the
scores stay comparable. Passing the safeguards is a precondition, not an
answer-quality score.

**Exercise:** write down the two or three lowest scores, as question and metric
(for example `live-gas-exposure` and `limits`). For each one, open the report,
find the question under `live_cases` and read its `runs[].answer` and the
`reason` for the score. Note in one sentence what the answer misses. You bring
this list to Lab 3; don't change any code yet. For one question and metric,
describe the answer behavior you want to improve, for example:

- Cover the question's expected points using every relevant source
  (`response_completeness`).
- Address each part of the question (`relevance`).
- Cite every figure with supporting evidence (`citation_quality`).
- Keep figures in their source units instead of inventing a conversion or
  combined figure (`groundedness`).
- State which periods the sources cover and what synthetic or stale data
  cannot establish (`limitation_quality`).

Keep the change small enough to test with one missing, stale, contradictory
or invalid evidence case. Keep the report, model and sample-source
configuration for Lab 3; Lab 2 practices GitHub Copilot skills separately.

**Troubleshooting:** if the table is missing, or a row shows `-` instead of
scores followed by an error type, the model call failed; fix the settings in [setup](setup.md) and run
the command again. Without model settings you can still run
`python -m workshop_lab research evaluate`, which checks the safeguards only
and saves no content scores. A case listed under `Blocked by provider content
filter (not scored)`, such as `live-injection-resistance`, means your model
provider's safety filter refused the request. That isn't a settings error or an
agent failure, and the case has no score. Keep the filter on and leave the case
as it is; score comparisons skip it.

## 5. Graduate to live sources

**Objective:** replace sample data with your own systems, one source at a time.
**Prerequisites:** steps 1 to 4 complete, and access approved by the owner of
each system you connect. Do Labs 2 and 3 with sample data first; their expected
results assume it.

Each source has its own switch. Set `RESEARCH_<SOURCE>_MODE=live` in `.env` and
add that source's settings; values already set in your terminal take precedence
over `.env`. A live source that is misconfigured or unreachable returns an
error, never sample data. ERCOT is the exception: it uses a local mock of the
ERCOT Public API until you add credentials, and labels that evidence `mock`.
Safeguard controls and the scored questions always use sample data, so your
Lab 1 baseline stays comparable whichever sources you switch to live. To score
answers from your live sources, run:

```powershell
python -m workshop_lab research evaluate --live --live-data --out artifacts\research\live-data.json
```

**Expected:** a `Data: configured` line, then scores for the live-data
questions. These check what the answer covers, such as a price per MWh, the
observation time and the reporting period, not specific numbers. A question
whose source is not live, or whose answer uses `mock`, sample or unavailable
evidence from any source, is
listed under `Incompatible data (not scored)` with the reason, and the model is
not called when that is known in advance. Every report records each source's
configured mode under `configured_source_modes` and the mode actually used under
`source_modes`, for example `live` and `mock` for ERCOT without credentials.
Don't compare a live-data report with a sample-data baseline; the command refuses.

| Source | Live option |
|---|---|
| `research` | Always your own ingested PDFs; there is no live mode to configure. |
| `weather` | Built in: public Open-Meteo forecast for one fixed location. |
| `financials` | Built in: public SEC company facts for one company. |
| `snowflake` | Built in: you provide a read-only user and one view. |
| `rightangle` | You provide a read-only HTTPS service in front of RightAngle. |
| `ercot` | Built in: ERCOT Public API prices and demand, with a local mock until you add credentials. Optional ercot.com search through Foundry. |

Only Snowflake has a built-in SQL connector. Any other database needs its own
adapter in `src/workshop_lab/research/sources.py`, or it can sit behind the same kind of
HTTPS service as RightAngle.

### Weather and financials

```powershell
$env:RESEARCH_WEATHER_MODE = 'live'
$env:RESEARCH_WEATHER_LATITUDE = '29.76'
$env:RESEARCH_WEATHER_LONGITUDE = '-95.37'
python -m workshop_lab research search weather "temperature" --limit 1
Remove-Item Env:\RESEARCH_WEATHER_MODE, Env:\RESEARCH_WEATHER_LATITUDE, Env:\RESEARCH_WEATHER_LONGITUDE
```

**Expected:** one current Houston observation with ID `weather:live:...` and an
`api.open-meteo.com` citation.

For financials, the default company CIK is `1163165`. Set
`RESEARCH_FINANCIALS_CIK` to any other SEC CIK to use a different company:

```powershell
$env:RESEARCH_FINANCIALS_MODE = 'live'
$env:RESEARCH_FINANCIALS_USER_AGENT = 'Contoso Ltd admin@contoso.com'
python -m workshop_lab research search financials "revenues" --limit 1
Remove-Item Env:\RESEARCH_FINANCIALS_MODE, Env:\RESEARCH_FINANCIALS_USER_AGENT
```

| Variable | Value | Purpose |
|---|---|---|
| `RESEARCH_FINANCIALS_MODE` | `live` | Read live company facts from SEC EDGAR. |
| `RESEARCH_FINANCIALS_CIK` | `1163165` (default) | The company's SEC Central Index Key. Optional; any SEC CIK works, with or without leading zeros. |
| `RESEARCH_FINANCIALS_USER_AGENT` | `Contoso Ltd admin@contoso.com` | Identifies you to the SEC. Replace with your own organization and contact email. |

The SEC requires automated requests to name the requester and a contact email.
The agent reads
`https://data.sec.gov/api/xbrl/companyfacts/CIK0001163165.json`, which holds
reported facts such as revenue, net income, assets and cash flow.

**Expected:** one company fact with an ID starting
`financials:live:0001163165:` and a `data.sec.gov` citation. Its date is the
filing date, not today. Searches match fact names such as `revenues`.

### Snowflake

1. Install the connector:

   ```powershell
   python -m pip install -c requirements.lock -e '.[snowflake]'
   ```

2. Ask your Snowflake administrator for a service user with
   [key-pair authentication](https://docs.snowflake.com/en/user-guide/key-pair-auth)
   and a role with `USAGE` on the warehouse, database and schema, and `SELECT`
   on one view. Snowflake no longer allows password-only sign-in for service
   users, so use the password setting only if your account still permits it.
3. Create the view the agent reads. It must be named `RESEARCH_ANALYTICS` in
   the configured database and schema and return these columns:

   | Column | Content |
   |---|---|
   | `id` | Unique, stable record ID. |
   | `observed_at` | `TIMESTAMP_TZ`; when the value was observed, not when it was loaded. |
   | `text` | The searchable description, including book, location, commodity, period and quantity. |
   | `units` | Units for the quantities in `text`, such as `MMBtu`. |

   ```sql
   CREATE OR REPLACE SECURE VIEW RESEARCH_ANALYTICS AS
   SELECT <record_id>::STRING        AS id,
          <observed_timestamp>::TIMESTAMP_TZ AS observed_at,
          <description>::STRING      AS text,
          <unit_of_measure>::STRING  AS units
   FROM <your_table>;
   GRANT SELECT ON VIEW RESEARCH_ANALYTICS TO ROLE <read_only_role>;
   ```

   The agent runs one fixed query: rows whose `text` contains any search word,
   newest first.
4. Add the settings to `.env`:

   ```text
   RESEARCH_SNOWFLAKE_MODE=live
   RESEARCH_SNOWFLAKE_ACCOUNT=<orgname-accountname>
   RESEARCH_SNOWFLAKE_USER=<service-user>
   RESEARCH_SNOWFLAKE_PRIVATE_KEY_FILE=<path-to-rsa_key.p8>
   RESEARCH_SNOWFLAKE_PRIVATE_KEY_FILE_PWD=<passphrase, if the key is encrypted>
   RESEARCH_SNOWFLAKE_WAREHOUSE=<warehouse>
   RESEARCH_SNOWFLAKE_DATABASE=<database>
   RESEARCH_SNOWFLAKE_SCHEMA=<schema>
   RESEARCH_SNOWFLAKE_ROLE=<read_only_role>
   ```

   Use the account identifier without `.snowflakecomputing.com`. Warehouse,
   database, schema and role must be plain names (letters, digits and
   underscores). Keep the key file outside the repository.
5. Verify:

   ```powershell
   python -m workshop_lab research status
   python -m workshop_lab research search snowflake "gas" --limit 3
   ```

**Expected:** `status` shows `snowflake` with mode `live` and `available: true`;
it checks settings only. The search returns your rows with IDs
`snowflake:live:<id>` and citations `snowflake://RESEARCH_ANALYTICS#<id>`.
**Troubleshooting:** `Snowflake fetch failed (<error type>)` means the connection or
query failed; check the user's sign-in history and query history in Snowflake.
`Source observation timestamp must include a timezone` means `observed_at` is
not `TIMESTAMP_TZ`.

### RightAngle

The lab has no direct RightAngle client. Your team provides a read-only HTTPS
service, approved by the RightAngle owner, that queries RightAngle and returns
records in this format. The agent calls it as:

```text
GET <RESEARCH_RIGHTANGLE_ENDPOINT>?query=<search words>&limit=<1-20>
Authorization: Bearer <RESEARCH_RIGHTANGLE_TOKEN>
```

The service must respond with JSON, no redirects, within 20 seconds and under
20 MiB:

```json
{
  "records": [
    {
      "id": "ra-gas-20270114",
      "observed_at": "2027-01-14T14:00:00+00:00",
      "text": "Gulf gas position: purchased supply 82,000 MMBtu; delivery demand 67,000 MMBtu.",
      "units": "MMBtu",
      "record": {"book": "Gulf gas", "purchased": "82000", "delivery": "67000"}
    }
  ]
}
```

Return at most `limit` records. `id`, `observed_at` (with a timezone) and
`text` (up to 10,000 characters) are required; `units` and `record` are
optional. `query` contains lowercase search words; match them however suits
your data.

Add to `.env`:

```text
RESEARCH_RIGHTANGLE_MODE=live
RESEARCH_RIGHTANGLE_ENDPOINT=https://<your-service>/<path>
RESEARCH_RIGHTANGLE_TOKEN=<token>
```

The endpoint must use `https` and cannot include a query string, fragment or
user name.

```powershell
python -m workshop_lab research status
python -m workshop_lab research search rightangle "gas" --limit 3
```

**Expected:** `rightangle` shows mode `live` and `available: true`; results have
IDs `rightangle:live:<id>` and citations `<endpoint>#<id>`.
**Troubleshooting:** `RightAngle read-only adapter fetch failed (HTTPError)`
means the service rejected the call; check the token and the service logs.
`fetch failed (KeyError)` means a record is missing a required field, and
`invalid record` means `text` is over 10,000 characters.

### ERCOT

Start with the mock API. It answers the same requests as the ERCOT Public API
with sample responses, so you can try live mode without an account:

```powershell
$env:RESEARCH_ERCOT_MODE = 'live'
python -m workshop_lab research status
python -m workshop_lab research search ercot "Texas power demand" --limit 2
```

**Expected:** `ercot` shows mode `mock` and `available: true`. The search
returns a Houston hub price in `USD/MWh` and system demand in `MW`, with IDs
`ercot:mock:...`, citations starting `mock://api.ercot.com/` and text starting
`Mock ERCOT Public API response:`. Answers that use this evidence list it as
mock data.

To use the real API:

1. Register at [ERCOT API Explorer](https://apiexplorer.ercot.com/), subscribe
   to the public API product and copy your primary subscription key.
2. Add to `.env`:

   ```text
   RESEARCH_ERCOT_MODE=live
   RESEARCH_ERCOT_USERNAME=<API Explorer email>
   RESEARCH_ERCOT_PASSWORD=<API Explorer password>
   RESEARCH_ERCOT_SUBSCRIPTION_KEY=<primary key>
   RESEARCH_ERCOT_SETTLEMENT_POINT=HB_HOUSTON
   ```

   The settlement point is optional and defaults to `HB_HOUSTON`. The agent
   reads two reports: settlement point prices (NP6-905-CD) and system-wide
   demand (NP6-235-CD), latest values from yesterday onward.
3. Run the same `status` and `search` commands.

**Expected:** mode `live`, IDs `ercot:live:...` and citations starting
`https://api.ercot.com/api/public-reports/`.
**Troubleshooting:** if `status` still shows `mock` with a message such as
`ERCOT API request failed (HTTP 401): check RESEARCH_ERCOT_SUBSCRIPTION_KEY`,
sign-in or the request failed and the mock answered instead. The message names
the failing step, the HTTP status and the setting to check. Setting only some
of the three values makes ERCOT unavailable until you set all three. ERCOT
returns only the latest real-time price at your settlement point and the latest
system demand; asking for other hubs, dates or history returns the same
snapshot, and the search result tells the agent so.

#### Optional: ercot.com news and notices

The agent can also search ercot.com for market notices and reports through a
Foundry agent with Grounding with Bing Custom Search. Search results are cited
as narrative text and are never used as figures. Bing searches are billed
separately and send queries outside the Azure compliance boundary, so check
with your administrator first.

1. In the Azure portal, create a **Grounding with Bing Custom Search** resource,
   add a configuration (instance) whose allowed domain is `ercot.com`, and
   connect the resource to your Foundry project. See
   [Grounding with Bing tools](https://learn.microsoft.com/azure/foundry/agents/how-to/tools/bing-tools).
2. Install the extra, then create the agent:

   ```powershell
   python -m pip install -c requirements.lock -e '.[ercot-web]'
   $env:FOUNDRY_PROJECT_ENDPOINT = 'https://<resource>.services.ai.azure.com/api/projects/<project>'
   $env:RESEARCH_ERCOT_WEB_MODEL = '<model deployment>'
   $env:RESEARCH_ERCOT_WEB_CONNECTION = '<Bing Custom Search connection name>'
   $env:RESEARCH_ERCOT_WEB_INSTANCE = '<configuration name>'
   python -m workshop_lab research create-ercot-web-agent
   ```

3. Set `RESEARCH_ERCOT_WEB_AGENT=ercot-web-search` (the agent name printed by
   the previous command) and `RESEARCH_ERCOT_MODE=live`, then search:

   ```powershell
   python -m workshop_lab research search ercot "winter weather notice" --limit 5
   ```

**Expected:** after the price and demand results, ercot.com pages with
citations starting `https://www.ercot.com/` (or another ercot.com address) and
units `not applicable`.
**Troubleshooting:** no ercot.com results usually means the Bing configuration
does not allow `ercot.com`; sign in with `az login` if the agent call is
refused.

When you finish, set each mode back to `simulated` before repeating lab steps.
The Azure deployment in Lab 4 uses sample data for every source.
