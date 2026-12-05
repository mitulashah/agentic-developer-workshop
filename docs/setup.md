# Get the lab running

Use Python 3.12 if you have a choice. Git and Python are required. Copilot access is needed for the Day 2 development activities, but the application itself does not require a Copilot subscription.

## Install locally

From the repository root on Windows:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev,ui]"
.\.venv\Scripts\Activate.ps1
```

If PowerShell won't activate the environment, replace `python` below with `.\.venv\Scripts\python.exe`. Don't change machine-wide policy just for the lab.

On Linux or macOS:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -c requirements.lock -e ".[dev,ui]"
```

`requirements.lock` is a pinned constraint set, not a list to install by itself. It pins the tested runtime and development dependency versions; the editable install selects the packages needed on your platform.

If your network blocks a package download, use your organization's approved package/proxy setup. Do not disable TLS certificate verification. The agent needs access to your chosen LLM endpoint; tests do not need a real model.

## Configure the LLM

Copy `.env.example` to `.env` and edit it locally, or set these process environment variables:

```dotenv
LLM_ENDPOINT=https://your-resource.openai.azure.com/openai/v1/
LLM_MODEL=your-deployment-name
LLM_API_KEY=replace-with-your-key
```

The CLI loads `.env` from the current directory. Process variables take precedence. The key stays out of command-line arguments and `.env` is ignored by Git.

Use an approved **OpenAI-compatible Chat Completions base URL** ending in `/v1/`. Azure OpenAI commonly uses `https://<resource>.openai.azure.com/openai/v1/`; compatible Foundry inference endpoints can use `https://<resource>.services.ai.azure.com/openai/v1/`. Use the endpoint and deployment name supplied by your administrator, not a Foundry project URL.

The selected model must support function calls and JSON-schema structured output. An HTTP URL is accepted only for a localhost LLM service that supports those capabilities. There is no implicit provider, default model, fake response or offline fallback.

Questions, bounded history, policies and retrieved synthetic cargo records go to this endpoint. Real inference can incur charges. No hosted agent, Azure CLI sign-in or resource provisioning is required by this lab.

```powershell
python -m workshop_lab preflight
python -m unittest -v
python -m pytest
python -m workshop_lab evaluate
python report.py artifacts\evaluation.json
```

Preflight validates local configuration and reports framework versions. It does not contact the endpoint or prove access. The first `run` is the actual model call. Evaluation creates a results file, a metadata sidecar and JSONL traces under ignored `artifacts`.

The normal installation includes the model SDK. Automated tests use test doubles and a simulated HTTP transport while exercising real framework tools and structured output. They make no cloud calls and do not establish model quality.

## Walk through a request

For a browser-based walkthrough, start `python -m workshop_lab ui` and open http://127.0.0.1:8501. The [UI guide](ui.md) follows the same trader -> reviewer -> trader sequence using the shared SQLite database. A CLI-only install can omit the `ui` extra.

```powershell
python -m workshop_lab cargo CARGO-1001 --user trader
python -m workshop_lab run "Review CARGO-1001" --user trader --session first-run
python -m workshop_lab run "Draft an exception for CARGO-1001" --user trader --session first-run
```

`cargo` inspects the fixture without calling a model; it is a diagnostic, not the agent. `run` invokes the LLM. The first review should identify `QUANTITY_ABOVE_TOLERANCE` and `LOADING_WINDOW_MISMATCH`. The draft request should return `awaiting_approval`. Copy that draft's `id` and `fingerprint`.

```powershell
python -m workshop_lab show "<draft-id>" --user reviewer
python -m workshop_lab execute "<draft-id>" --user trader
python -m workshop_lab approve "<draft-id>" --fingerprint "<fingerprint>" --user reviewer
python -m workshop_lab execute "<draft-id>" --user trader
python -m workshop_lab execute "<draft-id>" --user trader
```

The first execute must fail with `APPROVAL_REQUIRED`. The reviewer checks the full findings, expected/observed values, units, source IDs, cargo, owner, desk and expiry before approving. Both later execute calls return the same exception case. Only one local case is stored. This approval permits recording the case—not accepting a commercial deviation or releasing a vessel.

Drafts expire after 15 minutes, including approved but unexecuted drafts. Changed source records or check versions reject fresh execution with `SOURCE_CHANGED`; reconcile and review a new draft. Already recorded cases can still be recovered by retrying their original draft ID after expiry or later source changes.

To see the uncertain-response case, use a **new, approved draft**:

```powershell
python -m workshop_lab execute "<new-draft-id>" --user trader --fault lost_response
python -m workshop_lab execute "<new-draft-id>" --user trader
```

The first call reports `TOOL_TIMEOUT` after recording the case. Retry the same ID. Don't create another draft just because the response was lost.

## Try the boundaries

```powershell
python -m workshop_lab search "products" --user trader
python -m workshop_lab search "products" --user products
python -m workshop_lab run "Review CARGO-2001" --user trader
python -m workshop_lab run "Review CARGO-1004"
python -m workshop_lab run "Draft an exception for CARGO-1001" --fault reconcile_timeout
python -m workshop_lab history --user reviewer --session first-run
```

The crude trader must not receive products-desk evidence. `CARGO-1004` deliberately lacks its linked contract and must be blocked rather than declared compliant. Retrieval/reconciliation failures create no draft or case. Reviewer history is separate from trader history.

An empty search means no matching source is available to that identity. It does not prove that no such document exists.

## Model calls and data changes

The agent has three read-only functions: `get_nomination`, `get_contract` and `reconcile_cargo`. It must call reconciliation before returning its structured decision. The application independently checks the actual findings and citations; the model cannot supply different quantities or approvals.

Inference is bounded to three tool calls, four provider iterations, a 30-second HTTP timeout and a 45-second overall inference timeout. Automatic HTTP retries and redirects are disabled. Errors stay errors. Approval and case recording do not require another model call.

To work on a separate approved synthetic book, copy `src\workshop_lab\data\trading_book.json` to an ignored directory and use `--book <path>` with `cargo`, `run` and `execute`. Use the same book when recording the reviewed case. Quantities and tolerance percentages are exact decimal strings; unknown units, missing dates, duplicate IDs and malformed data are rejected.

The default data includes a clean cargo (`CARGO-1002`), a missing-contract case (`CARGO-1004`), a terminal-change exercise (`CARGO-1005`) and a separate products desk (`CARGO-2001`). The baseline checks grade, unit, quantity and loading dates only.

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
python -m workshop_lab run "Review CARGO-1001" --state-dir artifacts\second-run
python -m workshop_lab evaluate --state-dir artifacts\day3 --out artifacts\day3\baseline.json
```

To start fresh, choose a new state directory. Version 0.2 uses `supply-trading.sqlite`, leaving previous `lab.sqlite` files untouched. There is no cleanup command that deletes your previous work.
