# Get the lab running

Use Python 3.12 if you have a choice. Git and Python are required. Copilot access is needed for the Day 2 development activities, but the application itself does not require a Copilot subscription.

## Install locally

From the repository root on Windows:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"
.\.venv\Scripts\Activate.ps1
```

If PowerShell won't activate the environment, replace `python` below with `.\.venv\Scripts\python.exe`. Don't change machine-wide policy just for the lab.

On Linux or macOS:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -c requirements.lock -e ".[dev]"
```

`requirements.lock` is a pinned constraint set, not a list to install by itself. It pins the tested runtime and development dependency versions; the editable install selects the packages needed on your platform.

If your network blocks a package download, use your organization's approved package/proxy setup. Do not disable TLS certificate verification. Installation needs package access; the offline application does not need network access afterward.

```powershell
python -m workshop_lab preflight
python -m unittest -v
python -m pytest
python -m workshop_lab evaluate
python report.py artifacts\evaluation.json
```

Preflight reports the mode and framework version. It does not contact Azure or prove model access. Evaluation creates a results file, a metadata sidecar and JSONL traces. All generated state lives under ignored `artifacts` by default.

An offline-only installation skips the three live-transport tests. Install the live extra to run those mocked checks; it still does not require a cloud call.

## Walk through a request

```powershell
python -m workshop_lab run "Draft a VPN support ticket" --user alice --session first-run
```

The JSON result should say `awaiting_approval` and contain a draft. Copy its `id` and `fingerprint`. The following examples use placeholders; replace them with those exact values.

```powershell
python -m workshop_lab show "<draft-id>" --user bob
python -m workshop_lab execute "<draft-id>" --user alice
python -m workshop_lab approve "<draft-id>" --fingerprint "<fingerprint>" --user bob
python -m workshop_lab execute "<draft-id>" --user alice
python -m workshop_lab execute "<draft-id>" --user alice
```

The first execute must fail with `APPROVAL_REQUIRED`. Bob reviews the summary, owner, source policy and expiry before approving. Both later execute calls return the same ticket. Only one simulated ticket is stored.

Drafts expire after 15 minutes, including approved but unexecuted drafts. Create a new draft and review it if the old one expires. A recovered, already executed ticket can still be read by retrying its draft ID after expiry.

To see the uncertain-response case, use a **new, approved draft**:

```powershell
python -m workshop_lab execute "<new-draft-id>" --user alice --fault lost_response
python -m workshop_lab execute "<new-draft-id>" --user alice
```

The first call reports `TOOL_TIMEOUT` after committing the ticket. Retry the same ID. Don't create another draft just because the response was lost.

## Try the boundaries

```powershell
python -m workshop_lab search "payroll" --user alice
python -m workshop_lab search "payroll" --user payroll
python -m workshop_lab run "Draft a VPN ticket" --fault search_timeout
python -m workshop_lab history --user bob --session first-run
```

Alice must not receive the restricted source. The fictional payroll identity can see its synthetic policy, not employee data. A search timeout returns an explicit blocked result and creates no draft. Bob's history is separate from Alice's.

An empty search means no matching source is available to that identity. It does not prove that no such document exists.

## Opt into a live model

Don't do this unless the project, data and model use are approved. Live mode sends the question, bounded session history and available synthetic policy text to the configured Foundry model and can incur charges.

```powershell
python -m pip install -c requirements.lock -e ".[dev,live]"
$env:FOUNDRY_PROJECT_ENDPOINT = "https://your-account.services.ai.azure.com/api/projects/your-project"
$env:FOUNDRY_MODEL = "your-deployment-name"
az login
python -m workshop_lab preflight --mode live
python -m workshop_lab run "Draft a VPN support ticket" --mode live --user alice --session live-demo
```

Use an existing commercial-Azure Foundry project and a deployment supporting function tools and structured output. You need Azure CLI installed and an identity authorized for model inference in that project. Follow your tenant's sign-in and role-assignment process; this repo doesn't grant roles or open a login window automatically.

`.env.example` shows the setting names. The CLI reads process environment variables; it does not load that file for you. The endpoint is validated as a commercial-Azure Foundry project URL and passed explicitly with the model and `AzureCliCredential`. It is not routed to public OpenAI.

Live inference is limited to three tool calls/iterations and a 45-second application timeout. The only model-callable tool is read-only knowledge search. A returned plan still needs source validation and explicit application approval before any simulated ticket is created.

The automated suite checks the live adapter with mocked transports and the real function-tool wrapper. It does **not** establish cloud access, model quality or prompt-injection resistance of a live model. Record those separately when you run your approved deployment.

## Exit codes and state

| Command | 0 | 1 | 2 |
|---|---|---|---|
| Application commands | Successful operation or explicit clarification | Not used | Invalid input, denied/unapproved operation, timeout or environment failure |
| `evaluate` | All control cases pass | One or more control cases fail | Evaluation cannot complete |
| `report.py` | Summary has no failures | Summary has failing cases | Invalid input/arguments |
| Participant comparison/gate, after implementation | Comparison/gate passes | Regression, missing case or gate failure | Invalid input/arguments |

Expected failures are part of the walkthrough. An approval refusal is not a broken installation.

Use `--state-dir` after an application subcommand to separate runs:

```powershell
python -m workshop_lab run "VPN help" --state-dir artifacts\second-run
python -m workshop_lab evaluate --state-dir artifacts\day3 --out artifacts\day3\baseline.json
```

To start fresh, choose a new state directory. There is no cleanup command that deletes your previous work.
