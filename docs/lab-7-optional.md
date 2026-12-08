# Lab 7, optional: Azure extraction, agent evaluation and deployment

This lab swaps the contract comparison app from Lab 6 onto Azure extraction
through configuration, evaluates the `contract-comparison` agent and deploys
the app. It needs an Azure subscription.

| Swap | Setting | Service |
|---|---|---|
| Extraction | `CONTRACTS_EXTRACTOR=document-intelligence` | Azure AI Document Intelligence, `prebuilt-layout` model |
| Extraction | `CONTRACTS_EXTRACTOR=content-understanding` | Azure Content Understanding in Foundry Tools, `prebuilt-layout` analyzer |

Use only the fictional samples or documents you are allowed to send to your
Azure resources. Azure analysis and model calls may incur charges.

## 1. Extract with Document Intelligence

**Objective:** extract sections with layout roles and page numbers from Azure.
**Prerequisites:** Lab 6; an Azure AI Document Intelligence (or Foundry Tools)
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
page numbers. Page headers, footers and page numbers are skipped.

**Exercise:** compare the pair with Document Intelligence and check the
statuses against Lab 6.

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

**Expected:** JSON with `provider: "content-understanding"`, sections and page
numbers.

**Troubleshooting:** `CONTRACTS_CU_ANALYZER` selects another analyzer, such as
a custom analyzer you created. An HTTP 404 usually means the analyzer ID or
region is wrong.

In the app, choose the extractor in **Processing options** > **Extraction**. Uploads can then include
Word documents and images, which local extraction does not read.

## 3. Evaluate the agent

**Objective:** measure the `contract-comparison` agent from Lab 6 against the
evaluation cases and improve its instructions.
**Prerequisites:** Lab 6 step 2.

```powershell
python -m workshop_lab contracts evaluate --reviewer foundry --out artifacts\contracts\evaluation-agent.json
python -m workshop_lab contracts evaluate --extractor document-intelligence --reviewer foundry --out artifacts\contracts\evaluation-agent-di.json
```

**Expected:** exit code 0 and 4 of 4 cases passing. Each case also checks that
the agent returned a summary. Where the rules left a term for review, a case
may accept more than one status from the agent.

**Exercise:** change `INSTRUCTIONS` in `src\workshop_lab\contracts\agent.py`,
run `python -m workshop_lab contracts agent-create` to publish a new version,
and evaluate again. Keep the change only if no case regresses.

**Troubleshooting:** `Agent response failed validation` names the check that
failed. If it repeats across runs, tighten the instructions and create a new
version. A failing `summary` check means the agent returned no summary.

## 4. Deploy to Azure

**Objective:** run the contract comparison app as a Container App with its own
Document Intelligence and Content Understanding resources and the
`contract-comparison` prompt agent.
**Prerequisites:** the [Azure deployment preparation](setup.md#optional-azure-deployment)
with the Lab 7 switches; the contracts extra installed locally.

Provisioning creates `di-lab-*` and `cu-lab-*` resources with local
authentication disabled. The app's managed identity has
**Cognitive Services User** on both and **Azure AI User** on the Foundry
account. Deploy the app, then create the prompt agent:

```powershell
azd deploy contracts-ui
azd env set CREATE_PROMPT_AGENTS true
azd hooks run postdeploy
azd env get-value CONTRACTS_UI_URL
```

**Expected:** the hook prints the name and version of the `contract-comparison`
agent. Later `azd deploy`
runs create a new version. In the app at `CONTRACTS_UI_URL`,
**Compare** reviews and summarizes with the deployed agent, and
**Document Intelligence** and **Content Understanding** extract with the
deployed resources.

**Exercise:** compare the sample pair with **Local** and then with
**Document Intelligence** extraction. The statuses should match Lab 6.

To run the CLI from your machine against the deployed resources, with
`AZURE_PRINCIPAL_ID` set during preparation. The deployed resource accepts only
Entra ID sign-in, so clear any key from step 1:

```powershell
Remove-Item Env:\DOCUMENTINTELLIGENCE_KEY -ErrorAction SilentlyContinue
$env:DOCUMENTINTELLIGENCE_ENDPOINT = (azd env get-value DOCUMENTINTELLIGENCE_ENDPOINT)
python -m workshop_lab contracts evaluate --extractor document-intelligence --out artifacts\contracts\evaluation-azure.json
```

**Troubleshooting:** HTTP 403 from extraction or the reviewer means a role
assignment hasn't propagated yet; wait a few minutes. `Set FOUNDRY_PROJECT_ENDPOINT`
from the hook means provisioning hasn't finished. A UI that shows a placeholder
page hasn't been deployed yet; run `azd deploy contracts-ui`. When you're done
with every deployed lab, run `azd down --purge`.

## References

- [Document Intelligence layout model](https://learn.microsoft.com/azure/ai-services/document-intelligence/prebuilt/layout)
- [Content Understanding overview](https://learn.microsoft.com/azure/ai-services/content-understanding/overview)
- [Content Understanding Python SDK](https://learn.microsoft.com/python/api/overview/azure/ai-contentunderstanding-readme)
- [Foundry prompt agents](https://learn.microsoft.com/azure/ai-foundry/agents/overview)
