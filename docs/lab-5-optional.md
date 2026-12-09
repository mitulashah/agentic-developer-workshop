# Lab 5, optional: conversation history, memory, Foundry IQ and Snowflake MCP

In this optional lab you let the research agent follow a conversation, keep
user preferences across conversations, and index research PDFs with an Azure AI Search
custom indexer (Document Intelligence layout, APIM embeddings), retrieved
through a Foundry IQ knowledge base. You can also connect the `snowflake`
source to live Snowflake data through a Snowflake-managed MCP server.

**Prerequisites:** [Lab 4](lab-4-optional.md), step 1. Steps 2 and 3 need an
Azure subscription and Azure AI Search; step 3 also needs a Foundry project.
Step 4 needs a Snowflake account. Step 1 runs locally.

## 1. Conversation history and local memory

**Objective:** ask follow-up questions in one conversation and apply saved
preferences.

```powershell
python -m workshop_lab research memory add "Report power in MWh and gas in MMBtu."
python -m workshop_lab research ask "How exposed is the Gulf gas book if Houston weather stays mild?" --thread desk-1
python -m workshop_lab research ask "Which of those sources is the stalest?" --thread desk-1
python -m workshop_lab research threads
python -m workshop_lab research memory list
```

**Expected:** the follow-up answers in the context of the first question and
still cites evidence retrieved in that turn. The output includes `thread_id`,
`context_turns` and `memories_used`. Threads are saved under
`artifacts\research\threads` and memories in `artifacts\research\memory.json`.
Add `--no-memory` to ask without memories, and run
`research memory forget <id>` or `research memory forget --all` to remove them.

In the research UI, keep asking in the same chat to follow up, and select
**New conversation** to start over. The hosted agent from Lab 4, step 1 also keeps
history: send a second request with `previous_response_id` set to the first
response's `id`.

## 2. Memory in Azure AI Search

**Objective:** keep preferences in an Azure AI Search index instead of the
local file, so they follow you across machines.

With `RESEARCH_MEMORY=search`, `memory add` asks your research model (the
`LLM_*` settings from Lab 1) to turn your text into short preference
statements. Each statement is embedded through your APIM embedding endpoint
and stored with your scope. When you ask a question, the agent finds the
closest memories with a keyword and vector search.

You need:

- an Azure AI Search service (Basic or higher) with its managed identity on;
- an APIM embedding endpoint protected by a Microsoft Entra app, and the
  embedding model's vector size;
- working model settings from Lab 1.

| Identity | Needs |
| --- | --- |
| You | **Search Service Contributor** on the search service (creates the index) |
| You | **Search Index Data Contributor** on the search service (adds, reads and deletes memories) |
| You and the search managed identity | A token for the APIM app ID URI that APIM accepts. If the Entra app requires assignment, assign an app role to both. |

```powershell
az search service update -g <resource-group> -n <search-name> --identity-type SystemAssigned --auth-options aadOrApiKey --aad-auth-failure-mode http401WithBearerChallenge
$search = az search service show -g <resource-group> -n <search-name> --query id -o tsv
$me = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee $me --role "Search Service Contributor" --scope $search
az role assignment create --assignee $me --role "Search Index Data Contributor" --scope $search
```

Configure memory and create the index (example values; use your own):

```powershell
$env:RESEARCH_MEMORY = 'search'
$env:RESEARCH_MEMORY_INDEX = 'research-memory'
$env:RESEARCH_SEARCH_ENDPOINT = 'https://<search-name>.search.windows.net'
$env:RESEARCH_SEARCH_EMBEDDING_URL = 'https://apim-aigovernancehub-dev-me2-001.azure-api.net/foundry-apim/search-embedding'
$env:RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID = 'api://6f3ed4ee-e178-4e10-90a0-7b14c3a888ce/.default'
$env:RESEARCH_SEARCH_EMBEDDING_DIMENSIONS = '<vector size of the APIM embedding model>'
python -m workshop_lab research memory setup
python -m workshop_lab research memory add "I trade the ERCOT North hub. Report power in MWh and gas in MMBtu."
python -m workshop_lab research memory list
python -m workshop_lab research ask "How exposed is the Gulf gas book if Houston weather stays mild?"
```

**Expected:**

- `memory setup` reports the index name, `embedding_dimensions` and `auth`.
- `memory add` returns one or more short statements the model extracted, each
  with an `id`. Text that holds no preference returns an error and stores
  nothing.
- `memory list` shows only memories for `RESEARCH_MEMORY_SCOPE` (default
  `workshop-user`).
- `ask` reports `memories_used` and still cites evidence from this turn.
- `research memory forget <id>` deletes one memory; `research memory forget --all`
  deletes every memory in your scope.

## 3. Foundry IQ over a custom search indexer

**Objective:** index research PDFs with an Azure AI Search custom indexer and
retrieve them through a Foundry IQ knowledge base.

To create the same pipeline outside the labs, see
[Azure AI Search setup](ai-search-setup.md).

`search-setup` creates this pipeline:

1. A blob **data source** on your storage container.
2. A **skillset**: the Document Intelligence layout skill writes markdown
   sections (h1, h2), the split skill cuts 5,000-character pages with 500
   overlap, and a Web API skill embeds each page through your APIM embedding
   endpoint.
3. A **custom index** (`id`, `parent_id`, `content`, `title`, `url`,
   `header_1`, `header_2`, `discipline`, `content_vector`) with a Web API
   vectorizer that calls the same APIM endpoint for query vectors.
4. An **indexer** that reads the PDFs and projects one search document per page
   chunk.
5. A **search index knowledge source** on that index and a **knowledge base**.

You need:

- an Azure AI Search service (Basic or higher) with semantic ranker;
- a storage account and container for the PDFs;
- an Azure AI Services (Foundry) resource for Document Intelligence layout;
- an APIM embedding endpoint protected by a Microsoft Entra app, and the
  embedding model's vector size.

Turn on the search service's managed identity and give it access:

```powershell
az search service update -g <resource-group> -n <search-name> --identity-type SystemAssigned --semantic-search free --auth-options aadOrApiKey --aad-auth-failure-mode http401WithBearerChallenge
$searchMi = az search service show -g <resource-group> -n <search-name> --query identity.principalId -o tsv
$storage = az storage account show -g <resource-group> -n <storage-name> --query id -o tsv
$aiServices = az cognitiveservices account show -g <resource-group> -n <ai-services-name> --query id -o tsv
az role assignment create --assignee $searchMi --role "Storage Blob Data Reader" --scope $storage
az role assignment create --assignee $searchMi --role "Cognitive Services User" --scope $aiServices
```

| Identity | Needs |
| --- | --- |
| Search managed identity | **Storage Blob Data Reader** on the storage account (data source) |
| Search managed identity | **Cognitive Services User** on the AI Services resource (layout skill) |
| Search managed identity | A token for the APIM app ID URI that APIM accepts. If the Entra app requires assignment, assign an app role to the search identity. |
| You | **Search Service Contributor** and **Search Index Data Reader** on the search service |
| You | **Storage Blob Data Contributor** on the container (`ingest` uploads PDFs) |

```powershell
$search = az search service show -g <resource-group> -n <search-name> --query id -o tsv
$me = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee $me --role "Search Service Contributor" --scope $search
az role assignment create --assignee $me --role "Search Index Data Reader" --scope $search
az role assignment create --assignee $me --role "Storage Blob Data Contributor" --scope $storage
az storage container create --account-name <storage-name> -n research-reports --auth-mode login
```

Configure and create the pipeline (example values shown; use your own):

```powershell
$env:RESEARCH_INDEX = 'foundry-iq'
$env:RESEARCH_SEARCH_ENDPOINT = 'https://<search-name>.search.windows.net'
$env:RESEARCH_SEARCH_STORAGE_RESOURCE_ID = $storage
$env:RESEARCH_SEARCH_STORAGE_CONTAINER = 'research-reports'
$env:RESEARCH_SEARCH_EMBEDDING_URL = 'https://apim-aigovernancehub-dev-me2-001.azure-api.net/foundry-apim/search-embedding'
$env:RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID = 'api://6f3ed4ee-e178-4e10-90a0-7b14c3a888ce/.default'
$env:RESEARCH_SEARCH_EMBEDDING_DIMENSIONS = '<vector size of the APIM embedding model>'
$env:RESEARCH_SEARCH_AI_SERVICES_URL = 'https://foundry-aigw-dev-me2-aaird5a1.cognitiveservices.azure.com/'
$env:RESEARCH_SEARCH_INDEX = 'wells-standards-index'
$env:RESEARCH_SEARCH_SKILLSET = 'wells-standards-skillset'
$env:RESEARCH_KNOWLEDGE_SOURCE = 'wells-standards-ks'
python -m workshop_lab research search-setup
python -m workshop_lab research ingest path\to\report.pdf
python -m workshop_lab research search-status
python -m workshop_lab research ask "What do the research reports say about Gulf gas storage?"
```

Optional names: `RESEARCH_SEARCH_DATA_SOURCE`, `RESEARCH_SEARCH_INDEXER`,
`RESEARCH_KNOWLEDGE_BASE` and `RESEARCH_SEARCH_DISCIPLINE` (default
`research`).

**Expected:**

- `search-setup` reports the data source, index, skillset, indexer, knowledge
  source and knowledge base names, `embedding_dimensions` and `auth`.
- `ingest` uploads the PDF to `<container>/<sha256>/<name>` with `title`, `url`
  and `discipline` blob metadata, then reports `indexer_run` as `requested` or
  `already running`.
- `search-status` shows the last indexer run as `success` and
  `items_processed` of at least 1. Wait for this before you ask.
- Citations use `document://<hash>/<name>#section=<h1 > h2>&chunk=<id>`. The
  layout skill's markdown has no page numbers, so evidence shows `page` as not
  available, and the observation time is the retrieval time.
- `research status` shows the layout skill and Foundry IQ in the research
  provider.

**Troubleshooting:**

- Only PDFs can be ingested with `foundry-iq`. `RESEARCH_PDF_EXTRACTOR`
  applies to the local index only; the skillset does the extraction here.
- `search-setup` fails before calling Azure when a setting is missing or
  malformed. `RESEARCH_SEARCH_EMBEDDING_DIMENSIONS` must match the model's
  vector size exactly; if it was wrong, delete the index and run setup again.
- `search-status` errors from `embed-content` mean APIM rejected the search
  identity's token or returned a different shape. The skill and vectorizer
  send `values[].data.text` and expect `values[].data.vector`.
- Errors from `LayoutSkill` usually mean the search identity lacks
  **Cognitive Services User** or the AI Services URL is wrong.
- HTTP 403 from search or storage means a role is missing or hasn't applied
  yet. HTTP 400 from `search-setup` usually means semantic ranker or the
  managed identity isn't enabled.
- `memory add` errors from APIM embedding mean you can't get a token for the
  APIM app or the vector size doesn't match
  `RESEARCH_SEARCH_EMBEDDING_DIMENSIONS`. Recall errors from the vectorizer mean
  the search managed identity can't. If the size was wrong, delete the memory
  index and run `memory setup` again.
- Extraction, sign-in, search and memory errors never fall back to the local
  extractor, index or memory. Unset `RESEARCH_INDEX` or `RESEARCH_MEMORY` to
  return to the local defaults.
- Documents ingested into the local index aren't in Azure AI Search; ingest
  them again.
- Research state in a container resets when it restarts, including local
  threads and memories.

When you're finished, delete the search service with
`az search service delete -g <resource-group> -n <search-name>` and the
container's PDFs.

## 4. Live Snowflake through Snowflake-managed MCP

**Objective:** read live Snowflake data through a Snowflake-managed MCP server
instead of the Python connector.

This step is optional. Every lab runs with the built-in simulated Snowflake
data, and the connector path from [Lab 1](lab-1.md#snowflake) still works. Pick
one Snowflake connection:

| `RESEARCH_SNOWFLAKE_MODE` | Connection |
|---|---|
| `simulated` (default) | Built-in synthetic rows; no Snowflake account needed. |
| `live` | Snowflake Python connector with a read-only service user ([Lab 1](lab-1.md#snowflake)). |
| `mcp` | A Snowflake-managed MCP server that exposes one fixed search tool. |

The agent calls only the one search tool you name, with your search words.
It never writes SQL, and the MCP server never runs SQL the model wrote. What
the tool searches, and which rows it can return, is set up in Snowflake.

You need:

- a Snowflake-managed MCP server with one search tool, set up as described in
  [Snowflake MCP setup](snowflake-mcp-setup.md);
- a least-privilege Snowflake credential for that server, such as a token for
  a role that can only use the search tool. Ask your Snowflake administrator
  for it, and keep it out of the repository.

Add the settings to `.env`:

```text
RESEARCH_SNOWFLAKE_MODE=mcp
RESEARCH_SNOWFLAKE_MCP_URL=<MCP server URL from your Snowflake administrator>
RESEARCH_SNOWFLAKE_MCP_TOKEN=<least-privilege Snowflake token>
RESEARCH_SNOWFLAKE_MCP_TOOL=<name of the search tool>
```

Verify:

```powershell
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
```

**Expected:** `status` shows `snowflake` in `mcp` mode. The search returns rows
from your Snowflake search tool with Snowflake citations, and each row keeps
its own observation date and units.

To score answers from your live data (Model), run
`python -m workshop_lab research evaluate --live --live-data`. The
`live-data-snowflake` question is scored only when `snowflake` is in `mcp` or
`live` mode; otherwise it is listed as incompatible. The sample-data questions
from Labs 1 and 3 keep using synthetic rows, so your baseline is unaffected.

**Troubleshooting:**

- Errors from the MCP server never fall back to simulated data. Set
  `RESEARCH_SNOWFLAKE_MODE=simulated`, or remove it, to return to the
  synthetic rows.
- If the search fails, check that the token is valid, that its role can use
  the search tool (see [Snowflake MCP setup](snowflake-mcp-setup.md)), and
  that `RESEARCH_SNOWFLAKE_MCP_TOOL` matches the tool's name on the server.
- The hosted agent from Lab 4 can sign in to Snowflake with Microsoft Entra
  ID only if your Snowflake account supports and is configured for Entra
  External OAuth. Otherwise, use `mcp` mode locally.
