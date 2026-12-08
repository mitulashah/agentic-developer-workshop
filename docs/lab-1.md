# Lab 1: build a research baseline

In this lab you check which sources are ready, search each source, add a public
PDF, ask a cross-source question and save a local evaluation baseline. Complete
[setup](setup.md) before you start. Use only public or synthetic data in steps 1
to 6. Step 7 shows how to connect your own systems when you're ready.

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

## 7. Graduate to live sources

**Objective:** replace sample data with your own systems, one source at a time.
**Prerequisites:** steps 1 to 6 complete, and access approved by the owner of
each system you connect. Do Labs 2 and 3 with sample data first; their expected
results assume it.

Each source has its own switch. Set `RESEARCH_<SOURCE>_MODE=live` in `.env` and
add that source's settings; values already set in your terminal take precedence
over `.env`. A live source that is misconfigured or unreachable returns an
error, never sample data. `research evaluate` always uses sample data, so your
Lab 1 baseline stays comparable.

| Source | Live option |
|---|---|
| `research` | Always your own ingested PDFs; there is no live mode to configure. |
| `weather` | Built in: public Open-Meteo forecast for one fixed location. |
| `financials` | Built in: public SEC company facts for one company. |
| `snowflake` | Built in: you provide a read-only user and one view. |
| `rightangle` | You provide a read-only HTTPS service in front of RightAngle. |
| `ercot` | Not available. Connecting ERCOT requires a new adapter in `src/workshop_lab/research/sources.py`. |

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

For financials, set `RESEARCH_FINANCIALS_MODE=live`, a numeric
`RESEARCH_FINANCIALS_CIK` and `RESEARCH_FINANCIALS_USER_AGENT` with your
organization name and contact email, as SEC requires. Searches match fact names
such as `revenues`.

### Snowflake

1. Install the connector:

   ```powershell
   python -m pip install -e '.[snowflake]'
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

When you finish, set each mode back to `simulated` before repeating lab steps.
The Azure deployment in Lab 4 uses sample data for every source.
