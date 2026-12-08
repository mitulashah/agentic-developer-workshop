# Lab 4, optional: host and deploy the research agent

In this optional lab you serve the research agent through the Microsoft Foundry
hosting SDK, build its container and deploy it as a Foundry hosted agent.

**Prerequisites:** Labs 1 to 3 complete and model settings in `.env`, with an
API key or `LLM_AUTH=entra` after `az login` (see [setup](setup.md#2-configure-the-model)).
Step 4 needs an Azure subscription and the **Foundry Project Manager** role on
the project, which lets you deploy hosted agents and grant their identity
roles.

## 1. Serve the agent locally

**Objective:** run the research agent behind the Foundry hosting SDK server.

```powershell
python -m pip install -e '.[hosted]'
python -m workshop_lab research serve
```

**Expected:** the server listens on `127.0.0.1:8088`.

**Exercise:** in a second terminal, check readiness and send a question:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input='How exposed is the Gulf gas book if Houston weather stays mild?'; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

**Expected:** readiness returns success, and the POST returns one complete,
cited research result. Requests must use `store=true`.

**Troubleshooting:** if installing `.[hosted]` tries to change the Agent
Framework version, stop and check the pinned versions rather than downgrading.

## 2. Build the container

**Objective:** package the research agent as the container Foundry hosts.
**Prerequisites:** Docker.

Build from the repository root, not `deploy\research`:

```powershell
docker build --platform linux/amd64 -f deploy\research\Dockerfile -t research-agent:local .
docker run --rm -p 127.0.0.1:8088:8088 --env-file .env research-agent:local
```

**Expected:** the container serves the same endpoints as step 1. `.env` is
passed at run time and is never copied into the image. Stop any local server on
port 8088 first.

**Troubleshooting:** if Docker isn't available, skip this step; step 4 builds
the image in Azure.

## 3. Record a live baseline

**Objective:** record live-model results to compare the deployed agent with.

```powershell
python -m workshop_lab research evaluate --live --out artifacts\research\lab4-live.json
```

**Expected:** a report of the live cases, including any failures.

## 4. Deploy to Azure

**Objective:** run the research agent as a Foundry hosted agent and the
research UI as a Container App.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment)
with the Lab 4 switches. Unless you set `LLM_API_KEY`, both use Entra ID for
the model: the hosted agent signs in as its Foundry agent identity and the
research UI as the apps managed identity, each with the scope
`https://ai.azure.com/.default`.

```powershell
azd deploy research-agent
azd deploy research-ui
azd ai agent show research-agent
azd ai agent invoke research-agent "How exposed is the Gulf gas book if Houston weather stays mild?"
azd env get-value RESEARCH_UI_URL
```

**Expected:** `show` reports the agent version as active, and `invoke` returns a
research answer with citations. The research UI at `RESEARCH_UI_URL` shows the
sources and answers questions. Telemetry goes to Application Insights in
`rg-lab-foundry` (agent) and `rg-lab-apps` (UI).

To call the hosted agent from Python:

```powershell
python -m pip install 'azure-ai-projects==2.11.0' azure-identity
$env:FOUNDRY_PROJECT_ENDPOINT = (azd env get-value FOUNDRY_PROJECT_ENDPOINT)
$env:FOUNDRY_AGENT_NAME = 'agent-name-from-azd-ai-agent-show'
python -c "import json; from workshop_lab.research.hosted_client import ask_hosted; print(json.dumps(ask_hosted('How exposed is the Gulf gas book if Houston weather stays mild?'), indent=2))"
```

**Expected:** a validated research result with a `response_id`. Pass it as
`ask_hosted('<follow-up>', previous_response_id='<response_id>')` to ask a
follow-up in the same conversation.

**Exercise:** send the step 3 questions to the deployed agent with `ask_hosted`
and compare citations, source coverage, freshness, units, failure handling and
latency.

**Troubleshooting:**

- `azd ai agent monitor research-agent` shows the hosted agent's logs.
- An "Entra ID sign-in" error or a 401/403 from the model means that identity
  lacks model access. For the research UI, run `azd provision apps` again; for
  the hosted agent, open the agent in the Foundry portal, copy its agent
  identity and assign it **Azure AI User** on the Foundry account. Role
  assignments can take a few minutes to apply. Alternatively, run
  `azd env set LLM_API_KEY '<key>'`, `azd provision` and deploy both again.
- A UI that shows a placeholder page hasn't been deployed yet; run
  `azd deploy research-ui`.
- The first UI request after a period of inactivity is slow because the app
  scales to zero. Research state in the UI container resets when it restarts.

## 5. Add conversation history, memory and Foundry IQ

**Objective:** ask follow-up questions, keep user preferences across
conversations, and index research PDFs with Document Intelligence or Content
Understanding into Azure AI Search, retrieved through a Foundry IQ knowledge
base.
**Prerequisites:** step 1. Exercises B and C need Azure resources; exercise A
runs locally.

### A. Conversation history and local memory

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
**New conversation** to start over. The hosted agent from step 1 also keeps
history: send a second request with `previous_response_id` set to the first
response's `id`.

### B. Foundry memory store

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

### C. Document Intelligence or Content Understanding with Foundry IQ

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

When you're done with every deployed lab, run `azd down --purge`.
