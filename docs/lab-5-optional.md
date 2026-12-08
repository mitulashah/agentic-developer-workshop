# Lab 5, optional: conversation history, memory and Foundry IQ

In this optional lab you let the research agent follow a conversation, keep
user preferences across conversations, and index research PDFs with Document
Intelligence or Content Understanding into Azure AI Search, retrieved through a
Foundry IQ knowledge base.

**Prerequisites:** [Lab 4](lab-4-optional.md), step 1. Steps 2 and 3 need an
Azure subscription and a Foundry project; step 1 runs locally.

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

## 2. Foundry memory store

**Objective:** keep preferences in a Foundry memory store instead of the local
file.

Memory stores are a Foundry preview feature. They need chat and embedding model
deployments in your project and the **Azure AI User** role.

```powershell
python -m pip install -e '.[hosted]'
python -c "import os; from azure.identity import DefaultAzureCredential; from azure.ai.projects import AIProjectClient; from azure.ai.projects.models import MemoryStoreDefaultDefinition as D, MemoryStoreDefaultOptions as O; p=AIProjectClient(endpoint=os.environ['FOUNDRY_PROJECT_ENDPOINT'], credential=DefaultAzureCredential(), allow_preview=True); print(p.beta.memory_stores.create(name='research-memory', definition=D(chat_model='<chat-deployment>', embedding_model='<embedding-deployment>', options=O(user_profile_enabled=True, chat_summary_enabled=False))).name)"
$env:RESEARCH_MEMORY = 'foundry'
$env:RESEARCH_MEMORY_STORE = 'research-memory'
python -m workshop_lab research memory add "Report power in MWh and gas in MMBtu."
python -m workshop_lab research memory list
```

**Expected:** `list` shows the memories Foundry extracted for the
`RESEARCH_MEMORY_SCOPE` scope (default `workshop-user`). Foundry can only
forget a whole scope: `research memory forget --all`.

## 3. Document Intelligence or Content Understanding with Foundry IQ

**Objective:** extract research PDFs with an Azure service and retrieve them
through a Foundry IQ knowledge base.

Create a search service with semantic ranker and give your signed-in identity
**Search Service Contributor** and **Search Index Data Contributor**:

```powershell
az search service create -g <resource-group> -n <search-name> --sku basic --semantic-search free
$search = az search service show -g <resource-group> -n <search-name> --query id -o tsv
$me = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee $me --role "Search Service Contributor" --scope $search
az role assignment create --assignee $me --role "Search Index Data Contributor" --scope $search
az search service update -g <resource-group> -n <search-name> --auth-options aadOrApiKey --aad-auth-failure-mode http401WithBearerChallenge
```

Set the extractor and index, then create the index, knowledge source and
knowledge base:

```powershell
python -m pip install -e '.[contracts]'
$env:RESEARCH_PDF_EXTRACTOR = 'document-intelligence'   # or content-understanding
$env:DOCUMENTINTELLIGENCE_ENDPOINT = 'https://<resource>.cognitiveservices.azure.com/'
$env:RESEARCH_INDEX = 'foundry-iq'
$env:RESEARCH_SEARCH_ENDPOINT = 'https://<search-name>.search.windows.net'
python -m workshop_lab research search-setup
python -m workshop_lab research ingest path\to\report.pdf
python -m workshop_lab research ask "What do the research reports say about Gulf gas storage?"
```

For Content Understanding, set `CONTENTUNDERSTANDING_ENDPOINT` instead of
`DOCUMENTINTELLIGENCE_ENDPOINT`. Both services use Entra ID unless you set
their `_KEY` variables; your identity needs **Cognitive Services User** on the
resource.

**Expected:**

- `search-setup` reports the index (`research-chunks`), knowledge source
  (`research-ks`), knowledge base (`research-kb`) and `auth`.
- `ingest` reports `extractor` as the selected service and `retrieval` as
  `foundry-iq`. Page headers, footers and page numbers are not indexed.
- Research citations keep the `document://<hash>/<name>#page=<n>&chunk=<n>`
  form, and evidence shows `retrieved_via` as the Foundry IQ knowledge base.
- `research status` shows the extractor and Foundry IQ in the research
  provider.

**Troubleshooting:**

- Text-only files (`.txt`, `.md`) are always extracted locally.
- An extraction, sign-in, search or memory error never falls back to the local
  extractor, index or memory. Unset `RESEARCH_PDF_EXTRACTOR`,
  `RESEARCH_INDEX` or `RESEARCH_MEMORY` to return to the local defaults.
- HTTP 403 from search means a role is missing or hasn't applied yet; HTTP 400
  from `search-setup` usually means semantic ranker isn't enabled.
- Documents ingested before you switched to `foundry-iq` aren't in Azure AI
  Search; ingest them again.
- Research state in a container resets when it restarts, including local
  threads and memories.

When you're finished, delete the search service with
`az search service delete -g <resource-group> -n <search-name>`.
