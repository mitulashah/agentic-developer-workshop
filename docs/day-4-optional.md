# Day 4, optional: hosting and deeper evaluation

This day is wholly optional. Days 1–3 must be complete without Azure access.
The goal is a real Microsoft Foundry SDK hosting path, not a claim that a local
HTTP server or test double has already been deployed.

## 1. Inspect hosting readiness locally

**Objective:** distinguish SDK availability from protocol and deployed readiness.
**Prerequisites:** completed local lab; approved model settings for inference;
the compatible optional hosting bridge.

```powershell
python -m pip install -e '.[hosted]'
python -m workshop_lab research preflight
python -m workshop_lab research serve --state-dir artifacts\research
```

**Expected:** `workshop_lab.research.hosting` adapts the validated
`research.agent.run_research` backend through the real
`agent_framework_foundry_hosting.ResponsesHostServer` SDK. The bridge pin is
`agent-framework-foundry-hosting==1.0.0b261112`, compatible with core 1.26.0.
Default binding is `127.0.0.1`, SDK port `8088`. `RESEARCH_HOST` controls binding;
the CLI forwards the selected state directory through `RESEARCH_STATE_DIR`.
No source-tool or citation validation is bypassed by hosting.

**Exercise:** inspect the module and SDK contract; verify only SDK health/readiness
first. Then, with real model configuration, send a synthetic Responses-protocol
request according to the SDK's documented request shape. The bridge returns a
validated complete research result, not token-by-token model streaming.

In a second PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8088/readiness
$body = @{input='Compare synthetic Gulf gas supply and demand'; stream=$false; store=$true} | ConvertTo-Json
Invoke-RestMethod -Uri http://127.0.0.1:8088/responses -Method Post -ContentType application/json -Body $body
```

**Expected:** readiness tests the SDK server; the POST needs real model settings
and must fail explicitly if inference/configuration fails. A readiness response
alone is protocol smoke, not a successful research answer.
The supported custom-agent bridge uses `history_source="agent"` and requires
`store=true`; the SDK rejects `store=false` because it cannot enforce the wrapped
agent's internal storage behavior. The research callback processes the latest
user question, while SDK response persistence is a separate retained artifact.
`AGENTSERVER_STATE_ROOT` defaults to `<research-state-dir>\host-sdk`, not home
storage. Use only public/synthetic content and review SDK retention separately
from content-free research telemetry.

```powershell
$env:RESEARCH_STATE_DIR = 'artifacts\research'
python -m workshop_lab.research.hosting
```

This is the equivalent standalone entry point; don't start it while the CLI
server is still occupying the port. Hosted **Responses protocol** is a transport
contract; the research model still uses the pinned **Chat Completions** adapter.
**Troubleshooting:** the Foundry hosting SDK can constrain Agent Framework
versions; do not downgrade the core lab silently. A plain ASGI/HTTP fallback,
successful import or protocol smoke is not Azure-deployed verification.

## 2. Deploy through the real SDK path

**Objective:** run the same read-only research backend as a Foundry-hosted agent.
**Prerequisites:** Azure subscription/project with hosted-agent support, approved
region/model, identity and permissions, container/registry access, secrets and
cost/retention review. Follow the finalized SDK instructions below, not generic
`az` commands guessed from a different Foundry generation. Follow the repository's
[deployment guide](../deploy/research/README.md) and the current
[Foundry hosted-agent migration guide](https://learn.microsoft.com/azure/foundry/agents/how-to/migrate-hosted-agent-preview).
The retired `azure-ai-agentserver-agentframework` adapter and container protocol
1.0.0 are not the path for this lab. Current deployment uses protocol **2.0.0**,
dedicated agent identity and a dedicated agent endpoint.

Deployment packages the research code and real SDK server; the model's Chat
Completions endpoint remains distinct from the Foundry project/agent endpoints.
Source credentials stay server-side and default modes remain simulated until
explicitly enabled. Use `RESEARCH_HOST=0.0.0.0` only inside the protected deployment
container, not to publish the local unauthenticated lab to your network.

From the repository root, with Docker installed:

```powershell
docker build --platform linux/amd64 -f deploy\research\Dockerfile -t research-agent:local .
docker run --rm -p127.0.0.1:8088:8088 --env-file .env research-agent:local
```

**Expected locally:** the image runs the actual SDK server on port 8088.
The runtime `.env` is not baked into the image. Stop your local server before
starting the container on the same port. Container startup alone does not prove
inference.

Use Azure Developer CLI 1.23+ and the current Foundry agents extension:

```powershell
azd auth login
azd ext install azure.ai.agents
azd ai agent init
```

**Exercise before deployment:** review the generated `azure.yaml` with your
deployment owner. Use a hosted `azure.ai.agent` service, Responses protocol
`2.0.0`, repository-root build context and `deploy/research/Dockerfile`. Select an
authorized project/registry; configure runtime `LLM_ENDPOINT`, `LLM_MODEL`,
`LLM_API_KEY` securely, not as committed manifest literals. In the container use
`RESEARCH_HOST=0.0.0.0`, `PORT=8088`, `RESEARCH_STATE_DIR=/files/research`.
Review agent identity permissions and source modes before creating resources.

```powershell
azd up
azd ai agent show
azd ai agent monitor
```

**Expected:** only a successfully created/running hosted agent plus an observed
authenticated request and response establishes deployed verification.
**Exercise:** send one synthetic question, inspect cited source/tool activity,
trace correlation and missing-source behavior, then record resource and cost
cleanup responsibilities.
**Troubleshooting:** SDK import success, local serving and simulated HTTP tests
prove different layers. If deployment is unavailable or compatibility fails,
record the exact blocker and **Azure-deployed verification: not run**.

Deployment and authenticated client configuration are described in the linked
deployment guide. `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_AGENT_NAME` configure
the hosted client, not the research model. Its real Projects SDK binds
`get_openai_client(agent_name=...)` to the dedicated agent endpoint. Do not route a
hosted invocation through the model inference endpoint.

With the verified deployment name and project endpoint, invoke the implemented
client (these placeholder identifiers must be replaced with your resources):

```powershell
python -m pip install 'azure-ai-projects==2.11.0' azure-identity
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-account.services.ai.azure.com/api/projects/your-project'
$env:FOUNDRY_AGENT_NAME = 'your-deployed-research-agent'
python -c "import json; from workshop_lab.research.hosted_client import ask_hosted; print(json.dumps(ask_hosted('Compare synthetic Gulf gas supply and demand with citations and limitations.'), indent=2))"
```

**Expected:** authenticated SDK response validates as a `ResearchResult`; a
malformed response or service failure is explicit, with no local fallback.
The implemented client uses the SDK-required `store=true`; do not assume hosted
responses are ephemeral merely because telemetry excludes message contents.
**Troubleshooting:** verify deployment/agent status, identity permissions, project
endpoint and runtime model settings separately. This credential-dependent step
is **not run** until its actual request succeeds.

## 3. Evaluate a deployed slice without overstating quality

**Objective:** compare model and source behavior against the local baseline.
**Prerequisites:** verified live model or actual deployed agent; public inputs.

```powershell
python -m workshop_lab research evaluate --live --out artifacts\research\day4-live.json
```

**Expected:** this command evaluates the application's configured inference path;
it is not automatically a cloud evaluation job or proof of the deployed endpoint.
**Exercise:** evaluate actual deployed requests separately using their supported
SDK protocol; compare citations, source coverage, freshness, units, failure
handling, latency and costs. Include negative cases, not only fluent answers.
**Troubleshooting:** preserve failures and source-mode labels. No credentials
means not run. A local gate cannot certify production safety or trading accuracy.

## 4. Future Foundry IQ and cloud evaluation

**Objective:** identify a useful next experiment without making it a blocker.
**Prerequisites:** completed required lab and a separately agreed scope.

```powershell
python -m workshop_lab research status
python -m workshop_lab research evaluate --out artifacts\research\future-baseline.json
```

**Expected:** existing local baseline remains reproducible.
**Exercise:** propose replacing lexical retrieval with a permission-aware Foundry
IQ/knowledge retrieval adapter, preserving citations, source dates, units and
explicit unavailability. Separately plan cloud evaluation datasets, evaluator
versions, grounding/source checks, access, retention and budget.
**Troubleshooting:** neither IQ nor cloud evaluation is bundled merely because
it is discussed here. Availability, SDK/service versions and permissions need
verification. No invented CLI subcommand, migration requirement or credential-
dependent success claim belongs in the required lab.
