# Lab 9, optional: Deploy the labs to Azure

This lab deploys the workshop to your Azure subscription with the Azure
Developer CLI (`azd`) and Bicep. One `azure.yaml` describes everything:

| Component | Azure resource | azd service or layer |
|---|---|---|
| Foundry project and `gpt-4.1-mini` model deployment | Foundry account and project, Application Insights | `foundry` layer, `ai-project` service |
| Hosted research agent | Foundry hosted agent built from `deploy/research/Dockerfile` | `research-agent` |
| Research UI | Container App | `research-ui` |
| Contract comparison UI | Container App, Document Intelligence, Content Understanding | `contracts-ui` |
| Finance analysis UI | Container App | `finance-ui` |
| Contract and finance prompt agents | Foundry prompt agents | `postdeploy` hook |

The three UIs share one image, `deploy/apps/Dockerfile`, a Container Apps
environment, a container registry and a user-assigned managed identity. The
identity gets only these roles: **AcrPull** on the registry,
**Cognitive Services User** on the extraction resources and **Azure AI User**
on the Foundry account.

Deploying creates billable resources. Run the cleanup step when you're done.

## 1. Prepare azd

**Objective:** sign in and create an azd environment.
**Prerequisites:** an Azure subscription where you can create resource groups
and assign roles (**Owner**, or **Contributor** plus
**User Access Administrator**); Azure Developer CLI 1.27.1 or later; Azure CLI
with Bicep; Python with the repository installed (Lab 1).

```powershell
azd version
azd auth login
azd ext install azure.ai.agents
azd env new lab9
azd env set AZURE_LOCATION eastus2
```

**Expected:** `azd env list` shows `lab9` as the default environment.

**Troubleshooting:** if `azd` reports that a newer version is required, update
it. If the extension is already installed, run `azd ext upgrade azure.ai.agents`.

## 2. Choose what to deploy

**Objective:** deploy only the labs you need.

Each lab has a switch. All three default to `true`.

```powershell
azd env set DEPLOY_RESEARCH true
azd env set DEPLOY_CONTRACTS true
azd env set DEPLOY_FINANCE false
```

Content Understanding is available in a subset of regions. If your
`AZURE_LOCATION` doesn't support it, put the extraction resources in a
supported region:

```powershell
azd env set AI_SERVICES_LOCATION westus
```

To give your own account access to the extraction resources (for running the
contract CLI against them from your machine), add your object ID:

```powershell
azd env set AZURE_PRINCIPAL_ID (az ad signed-in-user show --query id -o tsv)
```

**Expected:** `azd env get-values` lists your choices.

## 3. Provision

**Objective:** create the Foundry project, model deployment and app resources.

Preview first. Each layer is previewed separately:

```powershell
azd provision foundry --preview
azd provision apps --preview
```

**Expected:** the `foundry` preview lists a resource group `rg-lab9-foundry`,
a Foundry account, project, model deployment, registry and Application
Insights. The `apps` preview lists `rg-lab9-apps` with a Container Apps
environment, registry, Log Analytics, Application Insights and one Container
App per enabled lab. With `DEPLOY_CONTRACTS=true` it also lists `di-lab-*`
and `cu-lab-*` resources.

Then provision:

```powershell
azd provision
```

**Expected:** both layers finish. `azd env get-values` now includes
`AZURE_AI_PROJECT_ID`, `FOUNDRY_PROJECT_ENDPOINT`, `LLM_ENDPOINT`,
`DOCUMENTINTELLIGENCE_ENDPOINT`, `CONTENTUNDERSTANDING_ENDPOINT` and a
`*_UI_URL` for each enabled lab.

**Troubleshooting:** `AuthorizationFailed` on a role assignment means your
account can't assign roles; ask for **User Access Administrator**. A quota
error on `gpt-4.1-mini` means the region lacks capacity; choose another
`AZURE_LOCATION` with a new environment. A Content Understanding location
error means `AI_SERVICES_LOCATION` is unsupported.

## 4. Set the research model key

**Objective:** give the research agent and research UI the model key.

The research agent calls the model through the v1 Chat Completions endpoint
with an API key. `LLM_ENDPOINT` and `LLM_MODEL` are set by provisioning. Copy
the key from the Foundry account (**Keys and Endpoint** in the Azure portal),
then:

```powershell
azd env set LLM_API_KEY '<key>'
azd provision apps
```

**Expected:** the research Container App gets an `llm-api-key` secret.

**Troubleshooting:** without a key, the research UI still shows sources,
documents and evaluations, but agent actions are disabled. If the account has
local authentication disabled, point the research agent at another
v1 endpoint that serves a `gpt-4.1-mini` deployment: set
`LLM_ENDPOINT_OVERRIDE` and `LLM_API_KEY`, then provision again.

## 5. Deploy

**Objective:** build the images in Azure and deploy every service.

```powershell
azd deploy
```

To deploy or redeploy a single service:

```powershell
azd deploy research-agent
azd deploy contracts-ui
```

Images are built remotely in the registries, so Docker isn't required on your
machine. Deploy only services whose lab you enabled in step 2.

**Expected:** each service reports success. UI services print their endpoint.

**Troubleshooting:** a UI that shows the placeholder page hasn't been deployed
yet; run `azd deploy <service>`. A build failure prints the registry build log;
check the `pip install` step first.

## 6. Create the prompt agents

**Objective:** create the `contract-comparison` and `finance-analyst` prompt
agents in your Foundry project.
**Prerequisites:** the contracts and finance extras installed locally
(`python -m pip install -c requirements.lock -e ".[contracts,finance]"`); the
**Azure AI User** role for your account on the Foundry project.

The `postdeploy` hook creates them when you opt in:

```powershell
azd env set CREATE_PROMPT_AGENTS true
azd hooks run postdeploy
```

Agents are created only for labs whose switch isn't `false`.

**Expected:** the hook prints the name and version of each agent. Later
`azd deploy` runs create a new version.

**Troubleshooting:** `Set FOUNDRY_PROJECT_ENDPOINT` means provisioning hasn't
finished. HTTP 403 means your account lacks **Azure AI User** on the project.

## 7. Use the deployed labs

**Objective:** call the hosted agent and open each UI.

```powershell
azd ai agent show research-agent
azd ai agent invoke research-agent "Compare synthetic Gulf gas supply and demand"
azd env get-value RESEARCH_UI_URL
azd env get-value CONTRACTS_UI_URL
azd env get-value FINANCE_UI_URL
```

**Expected:**

- The hosted agent returns a research answer with citations.
- The research UI shows the source registry and answers questions.
- In the contracts UI, **Document Intelligence** and **Content Understanding**
  extract with the deployed resources, and **Foundry agent** reviews with the
  `contract-comparison` agent.
- The finance UI analyzes the sample workbooks. With the prompt agent created,
  the Foundry reviewer answers with figures traced to cells.

**Exercise:** compare the sample contract pair in the contracts UI with
**Local** and then with **Document Intelligence** extraction. The statuses
should match Lab 5.

Telemetry from the UIs goes to the Application Insights resource in
`rg-lab9-apps`. Hosted agent telemetry goes to the Application Insights
resource in `rg-lab9-foundry`.

**Troubleshooting:** the first request after a period of inactivity is slow
because the apps scale to zero. Research state in the UI container is
temporary; it resets when the replica restarts. HTTP 403 from extraction or
the reviewer means a role assignment hasn't propagated yet; wait a few minutes.

## 8. Clean up

```powershell
azd down --purge
```

**Expected:** both resource groups are deleted and the Foundry and Azure AI
accounts are purged so their names can be reused.
