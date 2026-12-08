# Lab 6, optional: Azure extraction and a Foundry prompt agent

This lab swaps the contract comparison app from Lab 5 onto Azure services
through configuration. It needs an Azure subscription; skip it if you don't
have one. Nothing here changes the local path: `CONTRACTS_EXTRACTOR=local` and
the **Rules** reviewer keep working without Azure.

Two independent swaps are available:

| Swap | Setting | Service |
|---|---|---|
| Extraction | `CONTRACTS_EXTRACTOR=document-intelligence` | Azure AI Document Intelligence, `prebuilt-layout` model |
| Extraction | `CONTRACTS_EXTRACTOR=content-understanding` | Azure Content Understanding in Foundry Tools, `prebuilt-layout` analyzer |
| Review | `--reviewer foundry` or **Review: Foundry agent** | A Microsoft Foundry prompt agent named `contract-comparison` |

A configured Azure option never falls back to local behavior. Missing settings,
failed sign-in or service errors stop the comparison with an error.

> These Azure paths have tests that use client doubles; the lab authors have not
> run them against live Azure resources. Treat your first live run as the
> verification step and compare its results with the local evaluations.

Use only the fictional samples or documents you are allowed to send to your
Azure resources. Azure analysis and model calls may incur charges.

## 1. Extract with Document Intelligence

**Objective:** extract sections with layout roles and page numbers from Azure.
**Prerequisites:** Lab 5; an Azure AI Document Intelligence (or Foundry Tools)
resource; either a key or Entra ID sign-in (`az login`) with the
**Cognitive Services User** role on the resource.

```powershell
python -m pip install -c requirements.lock -e '.[contracts]'
$env:DOCUMENTINTELLIGENCE_ENDPOINT = 'https://your-resource.cognitiveservices.azure.com/'
# Optional; without a key, DefaultAzureCredential is used.
$env:DOCUMENTINTELLIGENCE_KEY = 'replace-locally'
python -m workshop_lab contracts sample-pdfs --out artifacts\contracts\samples
python -m workshop_lab contracts extract artifacts\contracts\samples\gas-supply-seller.pdf --extractor document-intelligence
```

**Expected:** JSON with `provider: "document-intelligence"`, 12 sections and
page numbers taken from each paragraph's bounding region. Page headers,
footers and page numbers are skipped.

**Exercise:** compare the pair with Document Intelligence and check the
statuses against Lab 5.

```powershell
python -m workshop_lab contracts compare artifacts\contracts\samples\gas-supply-seller.pdf artifacts\contracts\samples\gas-supply-buyer.pdf --extractor document-intelligence
python -m workshop_lab contracts evaluate --extractor document-intelligence --out artifacts\contracts\evaluation-di.json
```

Evaluations with an Azure extractor render every case to PDF first.

**Troubleshooting:** `Set DOCUMENTINTELLIGENCE_ENDPOINT` means the endpoint is
missing. HTTP 401 or 403 means the key or role assignment is wrong. If the
service labels a section heading differently, `extract` shows fewer sections;
compare its output with the local extraction. `CONTRACTS_DI_MODEL` selects a
different model ID.

## 2. Extract with Content Understanding

**Objective:** use the Content Understanding GA API (`2025-11-01`) through the
`azure-ai-contentunderstanding` SDK.
**Prerequisites:** a Microsoft Foundry resource in a region that supports
Content Understanding; a key or **Cognitive Services User** role. Some prebuilt
analyzers need default model deployments configured on the resource. If the
service reports missing defaults, follow
[Content Understanding prerequisites](https://learn.microsoft.com/azure/ai-services/content-understanding/quickstart/use-ai-foundry).

```powershell
$env:CONTENTUNDERSTANDING_ENDPOINT = 'https://your-resource.services.ai.azure.com/'
# Optional; without a key, DefaultAzureCredential is used.
$env:CONTENTUNDERSTANDING_KEY = 'replace-locally'
python -m workshop_lab contracts extract artifacts\contracts\samples\gas-supply-buyer.pdf --extractor content-understanding
python -m workshop_lab contracts evaluate --extractor content-understanding --out artifacts\contracts\evaluation-cu.json
```

**Expected:** `provider: "content-understanding"` with pages mapped from each
paragraph's span. When the analyzer returns no paragraphs, the app reads
sections from the returned Markdown instead.

**Troubleshooting:** `CONTRACTS_CU_ANALYZER` selects another analyzer, such as
a custom analyzer you created. An HTTP 404 usually means the analyzer ID or
region is wrong.

In the app, choose the extractor in **Extraction**. Uploads can then include
Word documents and images, which local extraction does not read.

## 3. Create the Foundry prompt agent

**Objective:** create a versioned prompt agent in your Foundry project.
**Prerequisites:** a Microsoft Foundry project with a deployed chat model;
`az login` with the **Azure AI User** role on the project.

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-resource.services.ai.azure.com/api/projects/your-project'
$env:CONTRACTS_AGENT_MODEL = 'your-model-deployment'
python -m workshop_lab contracts agent-create
```

**Expected:** `{"name": "contract-comparison", "version": "1"}`; running it
again creates the next version. The agent definition is a
`PromptAgentDefinition` with:

- instructions that treat contract text as untrusted data and allow three
  statuses: equivalent, different and needs review;
- a strict JSON schema response format (`contract_review`).

Inspect the new agent in the Foundry portal. `CONTRACTS_AGENT_NAME` changes the
agent name.

**Troubleshooting:** `Set CONTRACTS_AGENT_MODEL` means the deployment name is
missing. A 403 means your identity lacks the project role. A model deployment
that doesn't support structured outputs fails at creation or first call.

## 4. Review with the agent

**Objective:** let the agent review terms the rules could not settle, and see
how its output is checked.
**Prerequisites:** step 3.

```powershell
python -m workshop_lab contracts compare fixtures\contracts\gas-supply-seller.md fixtures\contracts\gas-supply-buyer.md --reviewer foundry
python -m workshop_lab contracts evaluate --reviewer foundry --out artifacts\contracts\evaluation-agent.json
```

**Expected:** the report has `reviewer: "foundry-agent"` and the agent name.
Only terms present in both documents that are labelled needs review, or
equivalent with differing wording, are sent to the agent. In the sample pair
those are confidentiality and assignment. The agent's answer is rejected
unless it:

- returns one finding for each term sent and no others;
- uses an allowed status;
- cites at least one supplied section ID from each document;
- includes a non-empty summary.

Different and missing results from the rules are never sent, so the agent
cannot hide a changed value or a missing term. Agent findings show
**Reviewed by Foundry agent** in the app.

The evaluations accept either `equivalent` or `needs_review` for
confidentiality and `different` or `needs_review` for assignment when the agent
reviews, and keep every other expectation.

**Troubleshooting:** `Agent response failed validation` names the rule that
failed; rerun to see whether it is consistent, then adjust the agent
instructions with `agent-create`. `Agent call failed` usually means the agent
name doesn't exist in the project.

## 5. Next steps

- Create a custom Content Understanding analyzer with a field schema for
  contract terms and point `CONTRACTS_CU_ANALYZER` at it. Keep the local
  evaluations as the regression check.
- Add Foundry evaluations for the agent using exported comparison reports.
  This is not wired into the app.

## References

- [Document Intelligence layout model](https://learn.microsoft.com/azure/ai-services/document-intelligence/prebuilt/layout)
- [Content Understanding overview](https://learn.microsoft.com/azure/ai-services/content-understanding/overview)
- [Content Understanding Python SDK](https://learn.microsoft.com/python/api/overview/azure/ai-contentunderstanding-readme)
- [Foundry prompt agents](https://learn.microsoft.com/azure/ai-foundry/agents/overview)
