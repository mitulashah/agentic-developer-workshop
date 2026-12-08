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
contract and finance agents are Foundry prompt agents created in Labs 5 and 7.
Their UIs select Foundry review by default when `FOUNDRY_PROJECT_ENDPOINT` is
set; local rules remain an explicit alternative. A failed configured agent call
does not switch to rules.

## Research: tools and source swaps

```mermaid
flowchart LR
    Q["Question"] --> A["Research agent"]
    M["Chat Completions model"] <--> A
    A --> T["search_source"]
    T --> R["SourceRegistry"]
    CFG["Per-source mode"] --> R
    R --> D["research: PDF index"]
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
source-tool activity and validates returned evidence IDs and inline citations.
The result includes evidence, source status, tool activity and limitations for
missing, stale, future or contradictory observations.

Each `RESEARCH_<SOURCE>_MODE` defaults independently to `simulated`; `live`
requires explicit configuration.

| Registry key | Local/default path | Live path or swap point |
|---|---|---|
| `research` | Uploaded text/PDF lexical index with page citations | Same local index with a live label; no OCR or embeddings |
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
or filing today does not make it current. Image-only PDFs provide no extracted
text. Source tools do not accept arbitrary SQL or perform operational writes.

Code: [agent and validation](../src/workshop_lab/research/agent.py),
[source registry](../src/workshop_lab/research/sources.py),
[PDF index](../src/workshop_lab/research/documents.py),
[ERCOT tools](../src/workshop_lab/research/ercot.py).
Try the source and agent commands in [Lab 1](lab-1.md).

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
Build and run this track in [Lab 5](lab-5-optional.md) and
[Lab 6](lab-6-optional.md).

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
Build and run this track in [Lab 7](lab-7-optional.md) and
[Lab 8](lab-8-optional.md).

## Runtime and Azure deployment

```mermaid
flowchart TB
    subgraph Local["Local entry points"]
        UI["Research CLI / UI"]
        HTTP["Responses client"]
        HOST["SDK Responses server"]
        CLIENT["ask_hosted client"]
        HTTP --> HOST
    end
    subgraph Azure["Azure runtimes"]
        FH["Foundry hosted agent"]
        RU["Research Container App"]
        CF["Contracts / finance apps"]
        PA["Foundry prompt agents"]
        ID["Apps managed identity"]
        CF --> PA
        ID -. access .-> RU
        ID -. access .-> CF
    end
    CORE["Research core per runtime"] --> MODEL["Chat Completions model"]
    HOST --> CORE
    UI --> CORE
    CLIENT --> FH
    RU --> CORE
    FH --> CORE
    AZD["azd: foundry layer"] --> FH
    AZD --> MODEL
    AZD --> APPS["azd: apps layer"]
    APPS --> RU
    APPS --> CF
```

Both research hosting paths wrap the same validated core. The local SDK server
listens on loopback by default. `ask_hosted` uses an agent-bound Foundry client;
the research UI calls the core directly, including when deployed to Container
Apps. The hosted bridge handles the latest user text as a standalone question;
it uses `history_source="agent"` and requires `store=true`. SDK response storage
is separate from research telemetry.

Research model calls use the pinned v1 Chat Completions adapter and `/v1/`
base URL, even though the outer hosting protocol is Responses. `LLM_*`
configuration stays server-side. Choose an API key or `LLM_AUTH=entra`, never
both. Entra uses `DefaultAzureCredential` with
`https://ai.azure.com/.default` on supported Azure model hosts; authentication
failure does not trigger a fallback.

[`azure.yaml`](../azure.yaml) defines the Foundry project/model and hosted
research service, then the dependent Bicep apps layer. The apps layer provisions
the registry, managed identity, Container Apps, monitoring and optional
extraction services. `DEPLOY_RESEARCH`, `DEPLOY_CONTRACTS` and `DEPLOY_FINANCE`
select app tracks. The postdeploy hook creates contract/finance prompt-agent
versions only with `CREATE_PROMPT_AGENTS=true`. Apps use their managed identity;
the hosted agent uses its separate Foundry identity for Entra model access.
Power BI and knowledge-base connections are configured separately.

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
    E["Research evaluate"] --> CTRL["Local control cases"]
    E -. live flag .-> LIVE["Live inference cases"]
    TRACK["Contracts / finance evaluate"] --> REPORT["Track evaluation reports"]
```

Research spans export only allowlisted metadata: trace/span IDs, timing, status,
source/mode and counts. Prompts, evidence, credentials and raw exception content
are excluded. Saved research runs contain the full result and evidence under
`artifacts/research/runs`; keep them distinct from
`artifacts/research/research-traces.jsonl`. The custom research tracer is not
automatic instrumentation of the contract and finance tracks.

`research evaluate` runs local safeguard controls; `--live` adds real model
calls. Contract and finance evaluations check their own fixtures, provenance
and output validation, with explicit Foundry reviewer selection for agent
calls. Local controls and SDK doubles do not measure live-model answer quality.

The research improvement loop links feedback to preserved runs, separates tuning
from evaluation cases, and compares baseline/candidate configurations with
genuine inference on identical frozen evidence. Promotion requires no regression
and explicit named-human approval; rollback is explicit. Candidates change
versioned guidance/retrieval settings, not application code or source systems.
The improvement export is a future optimizer seam, not a connected optimizer.

Code: [telemetry](../src/workshop_lab/research/telemetry.py),
[research evaluation](../src/workshop_lab/research/evaluation.py),
[improvement store](../src/workshop_lab/research/improvement.py),
[contracts evaluation](../src/workshop_lab/contracts/evaluation.py),
[finance evaluation](../src/workshop_lab/finance/evaluation.py).
Run the evaluation and improvement commands in [Lab 3](lab-3.md).
