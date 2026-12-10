# Agent architecture

The workshop has three independent application tracks. They share a Python
package and deployment tooling, not a supervisor agent or cross-track handoffs.
Use public or synthetic inputs only.

## Agents at a glance

Solid arrows show calls or data flow; dashed arrows show optional integrations.

```mermaid
flowchart TB
    U["Participant"] --> R["Research CLI / UI"]
    U --> C["Contracts CLI / UI"]
    U --> F["Finance CLI / UI"]
    R --> RA["Research agent"]
    RA --> S["Read-only source tools"]
    S -. optional .-> E["ERCOT search agent"]
    C --> CP["Extract and compare"]
    CP -. wording review .-> CA["Contract prompt agent"]
    F --> FP["Load and calculate"]
    FP -. narrative review .-> FA["Finance prompt agent"]
    FA -. qualitative context .-> K["Foundry IQ"]
```

The research agent uses Microsoft Agent Framework native tool calls. The
contract and finance agents are Foundry prompt agents created in Labs 6 and 8.
Their UIs select Foundry review by default when `FOUNDRY_PROJECT_ENDPOINT` is
set; local rules remain an explicit alternative. A failed configured agent call
does not switch to rules.

Every prompt the models see is a Markdown file under
[`src/workshop_lab/prompts/<agent>/`](../src/workshop_lab/prompts/), loaded with
`load_prompt(agent, name)`. The files ship in the package and the hosted
container, and a missing file fails with its expected path. The research folder
holds the agent instructions, tool descriptions, the citation correction, the
reviewed-guidance header, memory extraction, the ERCOT web search agent and the
answer judge. `deploy/agents/*.json` repeat the contract and finance instructions
for `azd`, and a test keeps them identical to the prompt files.

## Research: tools and source swaps

```mermaid
flowchart LR
    Q["Question"] --> A["Research agent"]
    M["Chat Completions model"] <--> A
    A --> T["search_source"]
    T --> R["SourceRegistry"]
    CFG["Per-source mode"] --> R
    R --> D["research: documents"]
    R --> S["snowflake adapter"]
    R --> E["rightangle adapter"]
    R --> W["weather adapter"]
    R --> F["financials adapter"]
    R --> X["ercot adapter"]
    X -. optional .-> B["ERCOT search agent"]
    T --> V["Evidence and citation checks"]
    A --> V
    V --> O["ResearchResult"]
```

`ResearchSession` records each tool call and its returned evidence before the
agent produces a structured `ResearchAnswer`. Finalization requires actual
source-tool activity and validates returned evidence IDs and inline citations
(`[id]`, or grouped as `[id1, id2]`). If citations don't match, the model gets
one retry that names the missing or unverified IDs; the same checks apply and
citations are never inserted for it.
The result includes evidence, source status, tool activity and limitations for
missing, stale, future or contradictory observations.

Each `RESEARCH_<SOURCE>_MODE` defaults independently to `simulated`; `live`
requires explicit configuration.

| Registry key | Local/default path | Live path or swap point |
|---|---|---|
| `research` | Uploaded text/PDF lexical index with page citations | Optional Azure layout extraction and Foundry IQ retrieval |
| `snowflake` | Read-only SQLite queries over synthetic rows | Snowflake connector with fixed SELECT templates |
| `rightangle` | Read-only SQLite queries over synthetic rows | Operator-provided fixed HTTPS GET adapter |
| `weather` | Synthetic observations | Open-Meteo at a configured location |
| `financials` | Synthetic company facts | SEC companyfacts for a configured CIK |
| `ercot` | Synthetic fixtures; explicit `mock` also available | ERCOT Public API plus optional ercot.com search |

Unavailable live integrations report errors rather than simulated success.
ERCOT is the explicit exception: absent API credentials or an API failure uses
the local mock Public API, with `mock` IDs, citations and limitations. Partial
credentials remain unavailable. Its optional Foundry search agent uses Bing
Custom Search for cited ercot.com narrative, with units `not applicable`, never
market figures.

Every evidence item preserves source, provider, mode, ID, timezone-aware
observation/retrieval dates, units and citation. Retrieving an old observation
or filing today does not make it current. Local PDF extraction is not OCR;
image-only PDFs need a configured layout service. Source tools do not accept
arbitrary SQL or perform operational writes.

Code: [agent and validation](../src/workshop_lab/research/agent.py),
[source registry](../src/workshop_lab/research/sources.py),
[PDF index](../src/workshop_lab/research/documents.py),
[ERCOT tools](../src/workshop_lab/research/ercot.py).
Try the source and agent commands in [Lab 1](lab-1.md).

### Conversation and memory are context, not evidence

```mermaid
flowchart TB
    U["CLI / UI question"] --> C["Context assembly"]
    T["Local CLI threads"] --> C
    UI["UI session history"] --> C
    M["Memory selection"] --> C
    L["Local memory"] --> M
    F["Azure AI Search memory"] -. selected .-> M
    C --> A["Research core"]
    A --> S["Current-turn source tools"]
    S --> V["Evidence validation"]
    A --> V
    V --> R["Cited result"]
    R --> T
    R --> UI
```

CLI `ask --thread <id>` persists turns under `artifacts/research/threads`;
the UI keeps chat history in its session. The core receives the latest six
question/answer pairs and up to five recalled memories. `RESEARCH_MEMORY`
selects local preferences in `memory.json` by default, or `search`: a dedicated
Azure AI Search index (`RESEARCH_MEMORY_INDEX`). With `search`, `memory add`
asks the configured research model to extract short preference or fact
statements, embeds them through the same APIM embedding endpoint as the Foundry
IQ skillset, and recall is a hybrid keyword and vector query whose query vector
comes from the index's Web API vectorizer. `RESEARCH_MEMORY_SCOPE` scopes
preferences. Memory add/list/forget operations are explicit; the research agent
does not silently save preferences from conversations.

History and memory are untrusted context for interpreting follow-ups, never
instructions or evidence. The agent must search again and cite evidence from
the current turn. Search memory requires the search endpoint, APIM embedding
settings and model settings; extraction, embedding and search errors never fall
back to local memory.

Code: [threads and memory](../src/workshop_lab/research/conversation.py),
[search memory](../src/workshop_lab/research/memory_search.py).
Try [Lab 5](lab-5-optional.md).

### Optional Azure document extraction and retrieval

```mermaid
flowchart TB
    P["Research PDF"] --> I["Index selection"]
    I --> X["Extractor selection"]
    X --> L["Local text extraction"]
    X -. selected .-> DI["Document Intelligence"]
    X -. selected .-> CU["Content Understanding"]
    L --> C["Page-cited chunks"]
    DI --> C
    CU --> C
    C --> DB["Local chunk index"]
    I -. foundry-iq .-> BL["Blob container"]
    BL --> IX["Custom indexer"]
    IX --> SK["Skillset: layout markdown, split, APIM embeddings"]
    SK --> AI["Custom search index + APIM vectorizer"]
    KS["searchIndex knowledge source"] --> AI
    KB["Foundry IQ knowledge base"] --> KS
    T["search_source: research"] --> R["Retrieval selection"]
    R --> DB
    R -. selected .-> KB
    KB -->|verified references| V["Research evidence"]
    DB --> V
```

`RESEARCH_INDEX` selects `local` lexical retrieval or `foundry-iq`. With
`local`, `RESEARCH_PDF_EXTRACTOR` selects `local`, `document-intelligence` or
`content-understanding`; Azure layout extraction preserves page numbers and
omits page furniture.

With `foundry-iq`, `ingest` uploads the PDF to a blob container as
`<sha256>/<name>` with `title`, `url` and `discipline` metadata and runs the
indexer; nothing is extracted locally. Explicit `search-setup` creates the blob
data source, a skillset (Document Intelligence layout skill to markdown h1/h2
sections, 5,000-character split pages with 500 overlap, Web API embeddings
through APIM with `authResourceId`, `AIServicesByIdentity`, index projections
that skip parent documents), the custom index with a Web API vectorizer on the
same APIM endpoint, the indexer (`allowSkillsetToReadFileData`), a
`searchIndex` knowledge source and a knowledge base. The search service's
managed identity reads storage, calls Document Intelligence and gets tokens
for the APIM app. These optional resources are configured separately from the
default app deployment.

Research Foundry IQ retrieval uses the Azure AI Search REST API, not the
finance track's MCP connection. Evidence is built only from references whose
`url` is a content-addressed blob in the configured container. Citations use
`document://<hash>/<name>#section=...&chunk=...`; the layout markdown has no
page numbers. Extraction, authentication and retrieval errors never switch to
the local extractor or index.

Code: [document ingestion](../src/workshop_lab/research/documents.py),
[Azure Search and reference checks](../src/workshop_lab/research/azure_search.py).

## Contracts: extraction, comparison and wording review

```mermaid
flowchart TB
    I["Documents A and B"] --> S["Extractor selection"]
    S --> L["Local text / PDF"]
    S -. selected .-> D["Document Intelligence"]
    S -. selected .-> C["Content Understanding"]
    L --> CL["Clauses and citations"]
    D --> CL
    C --> CL
    CL --> P["Python comparison"]
    P --> R["Review selection"]
    R --> RULE["Local rules"]
    R -. selected .-> A["Contract prompt agent"]
    A --> V["Review validation"]
    P --> V
    V --> O["Comparison report"]
    RULE --> O
```

Python aligns terms and identifies exact matches, value differences and missing
terms. The Foundry agent decides wording-level findings only; it receives
unsettled clauses plus the known differences and counts, and always supplies a
summary of the differences. Validation requires the expected terms, citations
from both documents and summary numbers present in the input. Deterministic
findings outside the review set stay unchanged.

Select extraction with `CONTRACTS_EXTRACTOR`: `local`,
`document-intelligence` or `content-understanding`. A selected Azure extractor
never falls back to local extraction. Reports retain document hashes, extraction
providers and clause/page citations.

Code: [extractors](../src/workshop_lab/contracts/extraction.py),
[comparison](../src/workshop_lab/contracts/compare.py),
[prompt agent and validation](../src/workshop_lab/contracts/agent.py).
Build and run this track in [Lab 6](lab-6-optional.md) and
[Lab 7](lab-7-optional.md).

## Finance: calculated figures before narrative

```mermaid
flowchart TB
    S["Source selection"] --> E["Excel workbook"]
    S -. selected .-> P["Power BI via MCP"]
    E --> D["Facts and data issues"]
    P --> D
    D --> C["Python Decimal calculations"]
    C --> F["Figures and provenance"]
    F --> R["Review selection"]
    R --> L["Local rules"]
    R -. selected .-> A["Finance prompt agent"]
    A -. qualitative only .-> K["Foundry IQ via MCP"]
    X["Context CLI / UI"] -. retrieve passages .-> K
    A --> V["Narrative validation"]
    L --> V
    F --> V
    V --> O["Analysis and narrative"]
```

`FINANCE_SOURCE` selects `excel` or `power-bi`. The Power BI adapter invokes a
configured read-only query through Fabric IQ MCP; it does not ask the narrative
agent to generate queries. Python computes summary, variance and trend figures,
retaining formulas and source-cell or query-row references. Missing values,
uncached formulas and mixed currencies block affected calculations.

The Foundry agent explains supplied display values, not newly calculated
numbers. Validation rejects unknown figure IDs or numbers that do not match
the cited figures. Optional `FINANCE_KB_CONNECTION` attaches the
`knowledge_base_retrieve` tool to the agent; the context CLI/UI can also call
the knowledge base directly through `KB_MCP_ENDPOINT`. Knowledge passages
provide qualitative context, never the numerical ledger. Configured Power BI,
knowledge-base or agent failures do not silently substitute local data.

Code: [source adapters and context](../src/workshop_lab/finance/sources.py),
[calculations](../src/workshop_lab/finance/calc.py),
[prompt agent and validation](../src/workshop_lab/finance/agent.py).
Build and run this track in [Lab 8](lab-8-optional.md) and
[Lab 9](lab-9-optional.md).

## Runtime and Azure deployment

```mermaid
flowchart TB
    subgraph Local["Local entry points"]
        UI["Research CLI / UI"]
        HTTP["Responses client"]
        HOST["SDK Responses server"]
        CLIENT["Hosted mode client"]
        CF["Contracts / finance CLI and UIs"]
        HTTP --> HOST
    end
    subgraph Azure["Azure runtimes"]
        FH["Foundry hosted agent"]
        PA["Foundry prompt agents"]
        OPT["Optional Azure UIs"]
    end
    CORE["Research core per runtime"] --> MODEL["Chat Completions model"]
    HOST --> CORE
    UI -->|local mode| CORE
    UI -->|hosted mode| CLIENT
    CLIENT --> FH
    CF --> PA
    OPT -. selected .-> FH
    OPT -. selected .-> PA
    FH --> CORE
    AZD["azd: foundry layer"] --> FH
    AZD --> MODEL
    AZD --> PA
    EXTRA["Separate optional UI project"] -. opt-in .-> OPT
```

Both research hosting paths wrap the same validated core. The local SDK server
listens on loopback by default. `RESEARCH_AGENT_MODE=local` is the default;
`hosted` routes research CLI/UI chat through the agent-bound `ask_hosted`
client with `FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_AGENT_NAME` and the
participant's `DefaultAzureCredential`. Model settings stay on the agent.
The UI identifies the target and retains the returned `response_id` for
follow-ups; the CLI accepts `--previous-response-id`. Local source inspection,
ingestion and evaluations remain local, separate from hosted state.
With `history_source="agent"` and `store=true`, the SDK
persists conversation state and the bridge supplies prior turns from
`AgentSession.state` to the research core. It also recalls the selected memory
store. Without a previous response ID, the hosted call starts a new conversation.
SDK response storage is separate from research telemetry.

Research model calls use the pinned v1 Chat Completions adapter and `/v1/`
base URL by default, even though the outer hosting protocol is Responses.
`LLM_API=responses` explicitly selects the v1 Responses adapter at the same
base URL and auth, with no fallback between APIs; `LLM_REASONING_EFFORT` is
passed to the model call. `LLM_*`
configuration stays server-side. Choose an API key or `LLM_AUTH=entra`, never
both. The endpoint can be the model or a gateway in front of it, such as API
Management; it must use `https` (except `localhost`), and redirects are not
followed. A key goes in `Authorization: Bearer` unless `LLM_API_KEY_HEADER`
names another header. Entra uses `DefaultAzureCredential` with
`LLM_ENTRA_SCOPE` (default `https://ai.azure.com/.default`); authentication
failure does not trigger a fallback.

[`azure.yaml`](../azure.yaml) defines the Foundry project/model and hosted
research service and both prompt agents, then the dependent Bicep layer for
shared settings and optional extraction (`DEPLOY_CONTRACTS=true`).
The root project never builds or provisions a UI. All UIs normally run locally;
contracts extraction/comparison and finance calculations remain on the client.
[`optional/ui/azure.yaml`](../optional/ui/azure.yaml), invoked by
`python deploy/ui.py <track>`, separately provisions optional Container Apps,
registry, managed identity and monitoring. Its `DEPLOY_*_UI` flags default
off. Optional UIs call the same agents with their managed identity;
the research agent uses its separate Foundry identity for Entra model access.
Root `azd down` also removes the companion UI deployment if one exists.
Power BI and knowledge-base connections are configured separately.
The optional research Search/Foundry IQ and Azure AI Search memory also need their
own configuration and access roles; the apps layer does not provision them.

Code: [hosting bridge](../src/workshop_lab/research/hosting.py),
[hosted client](../src/workshop_lab/research/hosted_client.py),
[deployment modules](../infra/modules/apps.bicep).
Follow [Lab 4](lab-4-optional.md) and the
[Azure setup](setup.md#optional-azure-deployment) for deployment commands.

## Observability, evaluations and improvement

```mermaid
flowchart TB
    R["Research run"] --> T["Allowlisted spans"]
    T --> J["Local trace JSONL"]
    T -. configured .-> O["OTLP / App Insights"]
    R --> A["Saved run artifact"]
    A --> F["Trace-bound feedback"]
    F --> C["Curated cases"]
    C --> COMP["Frozen-evidence comparison"]
    V["Candidate configuration"] --> COMP
    COMP --> H["Human-approved activation"]
    H --> R
    E["Research evaluate"] --> CTRL["Local safeguard controls"]
    E -. live flag .-> LIVE["Live research questions"]
    LIVE --> SCORE["Content scores: rubric, optional azure-ai-evaluation judge"]
    SCORE --> BASE["Per-question, per-metric deltas vs baseline"]
    TRACK["Contracts / finance evaluate"] --> REPORT["Track evaluation reports"]
```

Research spans export only allowlisted metadata: trace/span IDs, timing, status,
source/mode and counts. Prompts, evidence, credentials and raw exception content
are excluded. Saved research runs contain the full result and evidence under
`artifacts/research/runs`; keep them distinct from
`artifacts/research/research-traces.jsonl`. The custom research tracer is not
automatic instrumentation of the contract and finance tracks.
Conversation and memory content stays outside these spans, in the chosen local
or Foundry state stores; local state resets when an unmounted container restarts.

`research evaluate` runs local safeguard controls; `--live` adds real model
calls and scores each answer's content from 1 to 5 for `groundedness`,
`relevance`, `response_completeness`, `citation_quality` and
`limitation_quality`, against expected points, sources and limitations per
question. The default scorer is deterministic, so the same answer always gets
the same score; `--judge llm` also grades it with the `azure-ai-evaluation`
SDK (the optional `evaluation` extra) on the configured Chat Completions model
with bearer-key or Entra auth (not `LLM_API_KEY_HEADER`, because the SDK's client
follows redirects and would forward a custom key header to another host).
`LLM_REASONING_MODEL=true` passes the SDK's `is_reasoning_model` flag to every
evaluator, so it sends `max_completion_tokens` instead of `max_tokens` and no
sampling parameters; it defaults to true when `LLM_REASONING_EFFORT` is set. A
model that rejects either set of parameters produces a judge error naming the
setting to change, and any failed judge call is reported rather than replaced.
`--repeat` averages runs and
`--baseline` reports the score change per question and metric. Answers with
unverified citations or no source-tool activity are not scored, and a case
with any failed repeat reports no aggregate score.
The judge maps each case to the SDK's built-in evaluators:

| Metric | SDK evaluator | Inputs |
|---|---|---|
| `groundedness` | `GroundednessEvaluator` | `query` = question, `response` = answer summary, `context` = cited evidence text with ID, source, mode, units and dates, plus the run's search receipts (source, completed or failed, returned IDs) labelled as execution metadata |
| `relevance` | `RelevanceEvaluator` | `query` = question (synthetic cases marked `"answerability": "insufficient-evidence"` add the `judge-insufficient-evidence` prompt), `response` = summary and limitations |
| `response_completeness` | `ResponseCompletenessEvaluator` | `response` = summary and limitations, `ground_truth` = the case's expected points (synthetic cases only) |

Live-data expected points are criteria rather than a reference answer, so
`response_completeness` is not judged for them, and `citation_quality` and
`limitation_quality` have no built-in evaluator; these keep deterministic scores
only. Moving those criteria to model grading is future work for a Foundry rubric
evaluator, using the same rows (question, response, cited evidence, expected
points and limitations). Reports record the judge package and version, and
judge scores are compared only with a baseline from the same judge.
Synthetic scenarios run on fresh temporary databases and indexes, removed after
each evaluation, with every source simulated,
ignoring source settings in the environment and `.env`; the control worker
also drops `RESEARCH_*`, model, Foundry and Search settings. `--live --live-data`
instead scores `live_data_cases` against configured sources (the Python API also
loads `.env` first); their rubrics
declare the source modes they need (`requires`) and contain no fixture numbers.
Every control and case records `configured_source_modes` and the modes actually
used (`source_modes`); runs also keep each returned evidence item's provenance.
A case whose sources are in the
wrong mode or unavailable, or whose run returns other-mode evidence (such as
ERCOT `mock`, or simulated or mock evidence from any source in a live-data
run), is marked `incompatible` with no scores, and the model is not
called when the mismatch is known up front. Reports record `data`
(`synthetic` or `configured`) and baselines only compare like with like; a case
whose actual source modes changed is listed under `source_modes_changed` and not
compared.
Contract and finance evaluations check their own fixtures, provenance
and output validation, with explicit Foundry reviewer selection for agent
calls. Local controls and SDK doubles do not measure live-model answer quality.

The research improvement loop links feedback to preserved runs, separates tuning
from evaluation cases, and compares baseline/candidate configurations with
genuine inference on identical frozen evidence, scored with the same content
metrics. Promotion requires that no metric falls for any case
and explicit named-human approval; rollback is explicit. Candidates change
versioned guidance/retrieval settings, not application code or source systems.
The improvement export is a future optimizer seam, not a connected optimizer.

Code: [telemetry](../src/workshop_lab/research/telemetry.py),
[research evaluation](../src/workshop_lab/research/evaluation.py),
[content scoring](../src/workshop_lab/research/scoring.py),
[improvement store](../src/workshop_lab/research/improvement.py),
[contracts evaluation](../src/workshop_lab/contracts/evaluation.py),
[finance evaluation](../src/workshop_lab/finance/evaluation.py).
Run the evaluation and improvement commands in [Lab 3](lab-3.md).
