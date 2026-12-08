# Architecture: read-only research with visible evidence

## Follow one question end to end

**Objective:** identify deterministic work, model work and allowed local writes.
**Prerequisites:** [setup](setup.md), synthetic sources; model configuration only
for the final ask.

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

**Expected:** search yields source metadata without inference; ask uses actual
source tools and cites returned evidence. Observe the activity, not just fluent
answer prose. **Exercise:** trace one answer evidence ID back to its source
record or PDF page. **Troubleshooting:** unsupported IDs, missing source calls or
an answer after failed inference are grounding/control failures, not success.

## Swappable source contract

Evidence includes `id`, `source`, `provider`, `mode`, `observed_at`,
`retrieved_at`, `citation`, `text`, `units` and optional structured record fields.
Source status includes availability and detail; tool activity records tool/source,
evidence IDs, elapsed time and errors. Timestamps must include a timezone.

| Source key | Default | Boundary |
|---|---|---|
| `research` | Empty local library until ingestion | Lexical PDF/TXT/Markdown retrieval; page citations; optional `pypdf`; no OCR. |
| `snowflake` | Synthetic positions | Read-only fixed query templates; optional Snowflake connector extra, account permissions required for live mode. |
| `rightangle` | Synthetic ETRM evidence | Swappable read-only adapter; no bundled production vendor connection or mutation. |
| `weather` | Dated synthetic weather | Public provider when explicitly configured; location, observation time and unit matter. |
| `financials` | Synthetic disclosure evidence | Public financial/SEC context; filing period differs from retrieval date. |
| `ercot` | Dated synthetic demand/market evidence | Live is explicitly unavailable; no documented credential-aware endpoint is bundled. |

Each `RESEARCH_<SOURCE>_MODE` is independent. Simulated is the default; live is
explicit and cannot silently fall back. Synthetic values and dates are examples,
not estimates of today's market. A recent retrieval timestamp does not update a
historical document's publication/observation date.

### Inspect the synthetic scenario, not today's market

| Example | Quantity/unit | Observation date |
|---|---|---|
| Gas availability / revised demand / long | 82,000 / 67,000 / 15,000 MMBtu | January 14, 2027, 14:00 UTC |
| RightAngle operational context | Gas/storage quantities in MMBtu | January 14, 2027, 14:00 UTC |
| Houston weather example | Degrees Celsius | January 14, 2027, 14:00 UTC |
| ERCOT example | Demand MW; price USD/MWh | January 14, 2027, 14:00 UTC |
| Fictional financial disclosure | USD million | September 30, 2026, 00:00 UTC |

These intentionally dated synthetic fixtures may be future-dated relative to
your wall clock. Treat that as a scenario/clock warning, not current evidence.
Retrieve dates are generated when you read the records. PDF extraction dates
reflect ingestion; document publication dates must be verified separately.

## Analytical boundaries

Python/source adapters preserve units and deterministic quantities; the model
explains evidence, not executable trades. Do not invent density conversions or
aggregate gas MMBtu with electricity MW/MWh. Weather correlations do not prove
causality, filings can lag operations, and PDF extraction may lose table layout.
An answer should identify missing, stale, contradictory and non-comparable
evidence. Empty retrieval is not a negative factual finding.

Retrieved text is untrusted data, including embedded instructions. It cannot
authorize tool writes or override application instructions. Questions and
selected evidence can reach the configured model, so public/synthetic inputs are
mandatory. Persona labels or loopback binding are not production authentication.

## State and observability

Research defaults to `artifacts\research` and may write local indexes, reports
and traces. It does not open legacy state as research state and does not mutate
operational sources. OTel records allowlisted metadata, not prompts, document
text, keys or raw exceptions. See [Lab 3](lab-3.md) for inspection and [Lab 4](lab-4-optional.md)
for hosting; cloud deployment is not implied by local SDK use.
The custom Foundry bridge requires SDK response storage (`store=true`) and keeps
SDK state under the research state's `host-sdk` directory by default. This is
separate from metadata-only OTel spans and must have its own retention review.
The callback handles the latest user question; it does not claim stateless SDK
response storage.

## Contract comparison app (optional Labs 5 and 6)

`workshop_lab.contracts` is a separate application, not a research source.
An extractor (`local`, `document-intelligence` or `content-understanding`,
selected by `CONTRACTS_EXTRACTOR`) turns each document into numbered sections
with page numbers. Rules in `compare.py` align sections by term and assign
equivalent, different, missing or needs review with citations to both
documents. An optional Foundry prompt agent re-reviews only wording-level
findings; its output is schema-checked and cannot change different or missing
findings. Configured Azure options never fall back to local extraction.

## Finance analysis app (optional Labs 7 and 8)

`workshop_lab.finance` is another separate application. A source (`excel` or
`power-bi`, selected by `FINANCE_SOURCE`) returns ledger facts with a citation
for each cell or query row, plus data issues such as blank, non-numeric,
uncalculated-formula or mixed-currency amounts. `calc.py` computes every figure
in Python with `Decimal` and records its formula and inputs, so any figure can
be traced to source cells. A narrative, from rules or a Foundry prompt agent, is
accepted only when every number in it matches a figure it cites. The Power BI
source calls the Fabric IQ MCP server's `ExecuteQuery` tool; optional Foundry
IQ context comes from a knowledge base MCP endpoint. Configured services never
fall back to the local workbooks.

## Continuous improvement, not autonomous self-modification

Completed runs persist under `runs/<trace_id>.json` in the research state
directory. A participant records feedback against that trace, curates explicit
expected evidence/required/forbidden text into an evaluation or tuning case,
and creates a versioned guidance/retrieval candidate. A real-model comparison
uses frozen identical evidence for baseline and candidate so source drift cannot
masquerade as improvement.

Promotion requires a qualifying no-regression comparison and an explicit named
human approval; rollback is also explicit. Neither operation edits source code or
operational systems. Tuning cases are not held-out evaluation evidence. Exported
versioned runs/traces, feedback, cases and comparisons form a future Foundry
Optimizer seam, **not an implemented Optimizer integration**. See
[Lab 3](lab-3.md#5-close-the-continuous-improvement-loop).

## Compatibility, not a second research action

Legacy position commands remain unchanged. Their typed path is
`gather -> reconcile_position -> recommend -> prepare_action`, with actual native
read/reconcile tools, Python-derived immutable proposals and explicit named-human
approval/revalidation before atomic mocked submission. Research does not invoke
that path. Preserve legacy `position.sqlite`, older `supply-trading.sqlite` and
`lab.sqlite`, approval fingerprints, access rules, persisted clock and same-ID
recovery. No research recommendation grants permission to submit nominations.

The independent `report.py` comparison/gate exercises remain unfinished. Their
synthetic practice fixtures are not research traces or live evaluation results.
