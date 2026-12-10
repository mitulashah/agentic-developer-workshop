# Azure AI Search setup (one-off)

Use this guide to create the research PDF search pipeline on an Azure AI Search service you
already have, without working through the labs. One script creates these objects:

| Object | Default name | What it does |
| --- | --- | --- |
| Data source | `research-blobs` | Points at a blob container of PDFs |
| Index | `research-index` | One document per chunk, with a vector field and an APIM vectorizer for queries |
| Skillset | `research-skillset` | Document Intelligence layout to markdown, split into chunks, embed each chunk through APIM |
| Indexer | `research-indexer` | Runs the skillset over the container and fills the index |
| Knowledge source | `research-ks` | Foundry IQ `searchIndex` knowledge source on the index |
| Knowledge base | `research-kb` | Foundry IQ knowledge base over the knowledge source (optional) |

The script creates objects *inside* a search service. It does not create the search
service, storage account, AI Services resource, APIM or role assignments.

## Prerequisites

- Python 3.11 or later and this repository:

  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  python -m pip install -c requirements.lock -e ".[research]"
  az login
  ```

- These existing resources:
  - An Azure AI Search service, Basic tier or higher, with a system-assigned managed
    identity turned on. The knowledge base needs a service and region that support
    Foundry IQ knowledge bases; if yours doesn't, use `--skip-knowledge-base`.
  - A storage account and blob container for the PDFs.
  - An Azure AI Services (multi-service or Foundry) resource in the same region as the
    search service, for the Document Intelligence layout skill.
  - An APIM endpoint that returns embeddings in the format below, protected by an Entra
    app registration.

## Embedding endpoint contract

The indexer (one chunk per call) and the index's query vectorizer both call the same APIM URL
with `POST` and a bearer token for the app in `--embedding-auth-resource-id`. APIM must accept
the Azure AI Search custom skill format:

```json
{"values": [{"recordId": "0", "data": {"text": "chunk or query text"}}]}
```

and return:

```json
{"values": [{"recordId": "0", "data": {"vector": [0.012, -0.034]}, "errors": [], "warnings": []}]}
```

`--embedding-dimensions` must equal the length of `vector` (for example 1536 for
`text-embedding-3-small`, 3072 for `text-embedding-3-large`). To check, call APIM yourself
and count the values:

```powershell
$token = az account get-access-token --resource "api://<app-id>" --query accessToken -o tsv
$body = '{"values":[{"recordId":"0","data":{"text":"hello"}}]}'
$r = Invoke-RestMethod -Method Post -Uri "<embedding-url>" -Body $body `
  -ContentType "application/json" -Headers @{ Authorization = "Bearer $token" }
$r.values[0].data.vector.Count
```

## Roles

| Who | Role or access | Why |
| --- | --- | --- |
| Search managed identity | **Storage Blob Data Reader** on the storage account | Data source reads the PDFs |
| Search managed identity | **Cognitive Services User** on the AI Services resource | Layout skill (`AIServicesByIdentity`) |
| Search managed identity | A token for the APIM app that APIM accepts (assign an app role if the app requires assignment) | Embedding skill and query vectorizer |
| You | **Search Service Contributor** on the search service | Create, update, run, check and delete the objects |
| You | **Storage Blob Data Contributor** on the container | `upload` writes PDFs |
| You | **Search Index Data Reader** on the search service | Optional query check below |

```powershell
$searchMi = az search service show -n <search> -g <rg> --query identity.principalId -o tsv
$me = az ad signed-in-user show --query id -o tsv
az role assignment create --assignee $searchMi --role "Storage Blob Data Reader" --scope <storage-id>
az role assignment create --assignee $searchMi --role "Cognitive Services User" --scope <ai-services-id>
az role assignment create --assignee $me --role "Search Service Contributor" --scope <search-id>
az role assignment create --assignee $me --role "Storage Blob Data Contributor" --scope <storage-id>
```

The search service must also allow Entra sign-in:

```powershell
az search service update -n <search> -g <rg> --auth-options aadOrApiKey --aad-auth-failure-mode http401WithBearerChallenge
```

If you can only use an admin key, set `AZURE_SEARCH_API_KEY`; storage uploads still use
your Entra sign-in.

## Configuration

Every setting is a flag or environment variable. Flags win over environment variables,
which win over values in `--env-file`.

| Flag | Environment variable | Example |
| --- | --- | --- |
| `--endpoint` | `RESEARCH_SEARCH_ENDPOINT` | `https://contoso-search.search.windows.net` |
| `--storage-resource-id` | `RESEARCH_SEARCH_STORAGE_RESOURCE_ID` | `/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.Storage/storageAccounts/contosoreports` |
| `--container` | `RESEARCH_SEARCH_STORAGE_CONTAINER` | `research-reports` (default) |
| `--embedding-url` | `RESEARCH_SEARCH_EMBEDDING_URL` | `https://contoso-apim.azure-api.net/embeddings/search-embedding` |
| `--embedding-auth-resource-id` | `RESEARCH_SEARCH_EMBEDDING_AUTH_RESOURCE_ID` | `api://<app-id>/.default` |
| `--embedding-dimensions` | `RESEARCH_SEARCH_EMBEDDING_DIMENSIONS` | `1536` |
| `--ai-services-url` | `RESEARCH_SEARCH_AI_SERVICES_URL` | `https://contoso-ai.cognitiveservices.azure.com/` |
| `--discipline` | `RESEARCH_SEARCH_DISCIPLINE` | `research` (default) |
| `--data-source` | `RESEARCH_SEARCH_DATA_SOURCE` | `research-blobs` |
| `--index` | `RESEARCH_SEARCH_INDEX` | `research-index` |
| `--skillset` | `RESEARCH_SEARCH_SKILLSET` | `research-skillset` |
| `--indexer` | `RESEARCH_SEARCH_INDEXER` | `research-indexer` |
| `--knowledge-source` | `RESEARCH_KNOWLEDGE_SOURCE` | `research-ks` |
| `--knowledge-base` | `RESEARCH_KNOWLEDGE_BASE` | `research-kb` |

Names must be lowercase letters, digits and dashes. Put the values in a file such as
`.env.search` (git ignores it) and pass `--env-file .env.search`, or use
`.env` from the [setup guide](setup.md).

## Run it

All commands run from the repository root and print JSON.

1. Preview the definitions. This makes no Azure calls and needs no sign-in:

   ```powershell
   python deploy/search_setup.py create --env-file .env.search --dry-run --out artifacts/search-plan
   ```

   You see six `PUT` requests, and `artifacts/search-plan` has one JSON file per object to review.

2. Create the objects:

   ```powershell
   python deploy/search_setup.py create --env-file .env.search
   ```

   Add `--skip-knowledge-base` if your service doesn't support knowledge bases.

3. Add PDFs. `upload` stores each PDF as `<sha256>/<file name>` with `title`, `url` and
   `discipline` metadata, then starts the indexer:

   ```powershell
   python deploy/search_setup.py upload --env-file .env.search reports\outlook.pdf reports\storage.pdf
   ```

   If you copy PDFs into the container another way, set those three metadata values
   yourself, or the `title`, `url` and `discipline` fields stay empty. The research agent
   only cites chunks whose blob path is `<sha256>/<file name>` in this container.

4. Check progress:

   ```powershell
   python deploy/search_setup.py status --env-file .env.search
   ```

   Wait until `last_run` is `success` and `chunks` is above zero. `items_failed` and
   `errors` show per-document failures.

## Verify

- In the portal, open the search service and look at **Indexes**, **Skillsets**,
  **Indexers** and **Agentic retrieval > Knowledge sources**.
- Query the index with the APIM vectorizer (needs Search Index Data Reader):

  ```powershell
  New-Item -ItemType Directory -Force artifacts | Out-Null
  Set-Content artifacts/query.json '{"search":"storage outlook","vectorQueries":[{"kind":"text","text":"storage outlook","fields":"content_vector","k":3}],"select":"title,header_1,content","top":3}'
  az rest --method post --resource https://search.azure.com `
    --url "https://<search>.search.windows.net/indexes/research-index/docs/search?api-version=2026-10-01" `
    --body "@artifacts/query.json"
  ```

  Results with content confirm the layout skill, the embedding skill and the query
  vectorizer all work.

- To use the index from the research agent, set `RESEARCH_INDEX=foundry-iq` with the same
  settings (see [Lab 5](lab-5-optional.md)).

## Re-run and change

- `create` uses create-or-update, so rerunning it with the same settings is safe.
- After changing the skillset, reprocess everything:
  `python deploy/search_setup.py run --env-file .env.search --reset`.
- `run` without `--reset` processes only new or changed blobs.
- Azure AI Search can't change an existing field such as the vector dimensions. Delete the
  index (or all objects), then run `create` again and `run --reset`.

## Tear down

```powershell
python deploy/search_setup.py delete --env-file .env.search --yes
```

This deletes the knowledge base, knowledge source, indexer, skillset, index and data source,
in that order, and reports objects that were already gone. Blobs in the container, the
search service and role assignments stay. Add `--skip-knowledge-base` if you didn't create
one.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Set --endpoint or RESEARCH_SEARCH_ENDPOINT` | Pass the setting or check `--env-file` points at the right file. |
| `... must be ...` validation error | The named setting has the wrong format; compare it with the configuration table. |
| `HTTP 403` on `create` | You need Search Service Contributor, and the service must allow role-based access. |
| `HTTP 400` on `/indexes` mentioning a field | An existing index has a different shape, usually other vector dimensions. Delete it and rerun. |
| `HTTP 400` on `/knowledgebases` or `/knowledgesources` | The service or region doesn't support Foundry IQ; use `--skip-knowledge-base`. |
| `Azure Storage returned HTTP 403` on `upload` | You need Storage Blob Data Contributor on the container; role changes can take a few minutes. |
| Indexer errors about reading blobs | The search managed identity needs Storage Blob Data Reader. |
| Layout skill errors or `AIServicesByIdentity` failures | The search managed identity needs Cognitive Services User, and AI Services must be in the search service's region. |
| `embed-content` errors (401, 403 or timeouts) | APIM must accept the search identity's token for the app; check the app role assignment and the APIM policy. |
| Vector length errors | `--embedding-dimensions` doesn't match the APIM model. Recheck with the call above. |
| Queries return nothing but `chunks` is above zero | The query vectorizer can't reach APIM; check the same APIM access. |
| `sign-in failed` | Run `az login`, or check the account has access to the subscription. |
