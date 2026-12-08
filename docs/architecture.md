# Architecture

The research agent answers questions from read-only data sources and cites the
evidence it used. This page shows how a question flows through the components.

## Follow one question

**Prerequisites:** [setup](setup.md) complete. Model settings are needed only for
`ask`.

```powershell
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 2
python -m workshop_lab research ask "Explain the gas position using research, weather and ERCOT evidence; identify unsupported conclusions."
```

```text
CLI / Streamlit / hosting adapter
  -> Microsoft Agent Framework agent + read-only function tools
  -> source registry
     -> lexical PDF research | fixed-template Snowflake | RightAngle adapter
     -> public weather | financial disclosures | ERCOT
  -> typed evidence + tool activity
  -> structured answer + citations + limitations
  -> local research artifacts / metadata-only telemetry / evaluation
```

**Expected:** `search` returns evidence without calling the model. `ask` calls
the source tools and cites the evidence IDs they return.

**Exercise:** pick one evidence ID from an answer and find its source record or
PDF page.

**Troubleshooting:** an answer that cites unknown IDs or made no source calls is
rejected with an error.

## Evidence and sources

Each evidence record has `id`, `source`, `provider`, `mode`, `observed_at`,
`retrieved_at`, `citation`, `text`, `units` and optional structured fields.
Source status reports availability and detail. Tool activity records the tool,
source, evidence IDs, elapsed time and errors. Timestamps include a timezone.

| Source key | Default data | Description |
|---|---|---|
| `research` | Empty until you ingest a document | Word search over PDF, TXT and Markdown with page citations. Uses `pypdf`; no OCR. |
| `snowflake` | Synthetic positions | Fixed read-only query templates. Live mode needs the Snowflake extra and an account. |
| `rightangle` | Synthetic ETRM records | Read-only adapter for an HTTPS endpoint. |
| `weather` | Synthetic weather | Live mode uses the public Open-Meteo forecast. |
| `financials` | Synthetic disclosures | Live mode uses SEC company filings. |
| `ercot` | Synthetic demand and prices | Live mode is not available. |

Set each source's mode with `RESEARCH_<SOURCE>_MODE`. The default is
`simulated`; set `live` to use a real source.

### Sample scenario

| Example | Quantity and unit | Observation date |
|---|---|---|
| Gas availability / revised demand / long | 82,000 / 67,000 / 15,000 MMBtu | January 14, 2027, 14:00 UTC |
| RightAngle operational context | Gas and storage quantities in MMBtu | January 14, 2027, 14:00 UTC |
| Houston weather example | Degrees Celsius | January 14, 2027, 14:00 UTC |
| ERCOT example | Demand MW; price USD/MWh | January 14, 2027, 14:00 UTC |
| Fictional financial disclosure | USD million | September 30, 2026, 00:00 UTC |

Sample data is synthetic and may be dated in the future. The retrieval date is
the time you read a record; it does not change the observation date.

## Units and evidence quality

Quantities and units come from the source adapters in Python; the model explains
them. Gas (MMBtu) and power (MW, MWh) values are kept separate and are not
converted. Answers list missing, stale, contradictory or non-comparable
evidence. Use only public or synthetic content, because questions and evidence
are sent to the model.

## State and telemetry

Research files are written under `artifacts\research`: document indexes, run
records, evaluation reports and traces. Telemetry records operation names, IDs,
durations and status only, with no prompts, document text or keys. See
[Lab 3](lab-3.md) for inspection and [Lab 4](lab-4-optional.md) for hosting.
When hosted with the Foundry SDK, responses are stored under the `host-sdk`
folder of the research state directory.

## Continuous improvement

Each run is saved as `runs/<trace_id>.json` in the research state directory.
The improvement loop is:

1. Record feedback against a run.
2. Save expected evidence and required or forbidden text as an evaluation or
   tuning case.
3. Create a versioned candidate with new guidance or retrieval settings.
4. Compare baseline and candidate with the model on the same frozen evidence.
5. Promote the candidate with a named approver if nothing regressed, or roll
   back.

Promotion and rollback change only the active configuration. `research
improvement-export` writes runs, feedback, cases and comparisons to a JSON
file. See [Lab 3](lab-3.md#5-close-the-continuous-improvement-loop).

## Contract comparison app (optional Labs 5 and 6)

`workshop_lab.contracts` is a separate application. An extractor (`local`,
`document-intelligence` or `content-understanding`, selected by
`CONTRACTS_EXTRACTOR`) turns each document into numbered sections with page
numbers. Rules in `compare.py` align sections by term and mark each one
equivalent, different, missing or needs review, with citations to both
documents. An optional Foundry prompt agent re-reviews wording-level findings
only; it cannot change different or missing findings. If an Azure extractor is
configured and fails, the command reports an error.

## Finance analysis app (optional Labs 7 and 8)

`workshop_lab.finance` is another separate application. A source (`excel` or
`power-bi`, selected by `FINANCE_SOURCE`) returns ledger facts with a citation
for each cell or query row, plus data issues such as blank, non-numeric,
uncalculated-formula or mixed-currency amounts. `calc.py` computes every figure
in Python with `Decimal` and records its formula and inputs, so each figure can
be traced to source cells. A narrative, written by rules or a Foundry prompt
agent, is accepted only when every number in it matches a figure it cites. The
Power BI source calls the Fabric IQ MCP server's `ExecuteQuery` tool; optional
Foundry IQ context comes from a knowledge base MCP endpoint. If a configured
service fails, the command reports an error.

## Azure deployment (final steps of Labs 4, 6 and 8)

`azure.yaml` has two infrastructure layers. The `foundry` layer, provided by
the `azure.ai.agents` extension, creates the Foundry project, model deployment,
registry and Application Insights, and hosts the research agent from
`deploy/research/Dockerfile`. The `apps` layer (`infra/main.bicep`) creates a
Container Apps environment with one Container App per UI, built from the shared
`deploy/apps/Dockerfile`, plus Document Intelligence and Content Understanding
resources for the contracts lab. `DEPLOY_RESEARCH`, `DEPLOY_CONTRACTS` and
`DEPLOY_FINANCE` turn each lab's resources on or off. The apps share a
user-assigned managed identity with AcrPull, Cognitive Services User and Azure AI
User roles. A `postdeploy` hook creates the contract and finance prompt agents.
