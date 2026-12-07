# Agentic developer workshop

Start here if you don't already have an agent application to work on.

Build a **Supply & Trading Position Exception Agent** for a fictional Gulf Coast natural-gas desk. A demand forecast changes before the nomination deadline. The agent reads fake operational systems, reconciles the physical position, compares alternatives and prepares an exact nomination change. A named trader or scheduler approves that payload; the application revalidates it and submits to a **mocked local scheduling gateway** in the same approval action.

**The LLM is real and configurable. The operational systems are synthetic.** There is no offline agent fallback, real ETRM connection, pipeline submission, trade execution or money movement. A genuine model call has not yet been demonstrated with configured credentials; tests are not evidence of live-model quality.

The same application carries us through Days 1-3. Day 2 includes **270 minutes of GitHub Copilot development practice**, followed by **90 minutes on the use case**. Day 3 is required. Day 4 is wholly optional.

## The default position

`POS-GAS-1001` covers gas day **January 15, 2027**. A fresh demo starts its simulated clock at **January 14, 2027, 08:45 America/Chicago**. The nomination deadline is **09:30 CT**, giving 45 minutes initially.

| Evidence | Synthetic value |
|---|---:|
| Executed purchases / available supply | 82,000 MMBtu |
| Previous demand forecast | 82,000 MMBtu |
| Revised plant demand | 67,000 MMBtu |
| Existing plant delivery nomination | 82,000 MMBtu |
| Existing storage injection nomination | 0 MMBtu |
| Long position against revised demand | **15,000 MMBtu** |
| Storage inventory / maximum inventory | 40,000 / 80,000 MMBtu |
| Injection limit / available storage-route capacity | 20,000 / 15,000 MMBtu |
| Plant delivery-route maximum | 90,000 MMBtu |

Python uses exact `Decimal` values to detect the demand revision and outdated delivery nomination, check confirmation/freshness/capacity and compare the options. The recommended actionable option is **one atomic mocked nomination change**:

- Revise plant delivery from **82,000 to 67,000 MMBtu**.
- Nominate **15,000 MMBtu** of storage injection.

The invented storage fee of **0.08** plus routing cost of **0.04 per MMBtu** gives an estimated cost of **1,800**, compared with a potential imbalance penalty of **24,000** (`15,000 × 1.60`). These are lab assumptions, not real rates, quotes or savings guarantees.

This changes nominations, not physical inventory. Storage remains **40,000 MMBtu** at submission; later physical movement is outside the lab. The purchased **15,000 MMBtu remains net commodity inventory exposure**. Lowering delivery alone does not dispose of that gas.

Selling the excess is indicative only: the lab has no firm quote, credit validation or market-execution connector. Leaving the imbalance is an explicit risk decision outside this nomination-only lab. Stale, missing or contradictory evidence, insufficient storage/capacity, or a passed deadline blocks an executable proposal.

## What you can run

| Component | What it does |
|---|---|
| Synthetic operations | Versioned, freshness-labelled JSON feeds represent ETRM executed trades, supply, forecasts, nominations, transport, storage, confirmations and indicative cost assumptions. |
| Deterministic diagnostic | `position` reconciles the evidence without calling a model. It is not an offline agent. |
| Agent | A real Microsoft Agent Framework typed workflow uses native read-only tools and a structured `Plan` with `alternative_id`. |
| Human approval | A named authorized trader or scheduler approves an exact fingerprint; application code revalidates and submits locally. The agent cannot authorize or submit. |
| Monitor | Polls fake JSON, invokes the real agent only for changed actionable evidence and never authorizes or submits. |
| Local UI | Streamlit's Positions, Human approval and Submissions views show evidence, alternatives, exact prepared actions and durable receipts. |
| Tests / evaluation | Deterministic doubles and simulated SDK transports check controls. They do not measure a live cloud model. |

See the [architecture and boundaries](docs/architecture.md).

## Get started

Use PowerShell and Python 3.12; the supported Python range is 3.11-3.14.

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev,ui]"
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

Edit `.env` locally with an approved OpenAI-compatible **Chat Completions base URL ending in `/v1/`**, model/deployment name and key:

```dotenv
LLM_ENDPOINT=https://your-approved-inference-endpoint.example/v1/
LLM_MODEL=your-model-or-deployment
LLM_API_KEY=replace-with-your-key
```

The selected endpoint/model must support function calling and JSON-schema output. These settings stay server-side. Missing configuration and inference failures are explicit errors.

```powershell
python -m workshop_lab preflight
python -m workshop_lab position POS-GAS-1001
python -m workshop_lab run "Prepare an action for POS-GAS-1001" --user scheduler
python -m workshop_lab ui
```

Open **http://127.0.0.1:8501**. Use **Prepare action** or **Investigate position** in Positions. Inspect the full proposed delivery/storage payload and fingerprint in Human approval. **Approve submission** authorizes and submits; there is no reviewer-to-owner recording sequence. An authorized requester may approve their own agent-generated proposal. This is a named-human boundary, not a compulsory four-eyes policy. Missing model configuration disables agent actions only; position inspection and existing human decisions remain available.

For the CLI, copy the returned draft ID and exact fingerprint:

```powershell
python -m workshop_lab show "<draft-id>" --user trader
python -m workshop_lab approve "<draft-id>" --fingerprint "<exact-fingerprint>" --user trader
python -m workshop_lab monitor --interval 10 --cycles 2 --user scheduler
python -m workshop_lab evaluate
python -m pytest
```

The [setup guide](docs/setup.md) covers rejection, modification, monitor replay, uncertain-response recovery and fresh state. The [UI guide](docs/ui.md) follows the same backend controls.

## Follow the workshop

| Day | Work | Guide |
|---|---|---|
| 1 | Understand the position, inspect the build, exercise tools and boundaries, agree the build/evaluation plan. | [Day 1](docs/day-1.md) |
| 2 | Use Copilot to implement report comparison and a quality gate; then start one bounded use-case extension. | [Day 2](docs/day-2.md) |
| 3, required | Complete the extension and full human-authorized path, verify controls, evaluate and hand over. | [Day 3](docs/day-3.md) |
| 4, wholly optional | Explore deeper evaluation, tracing or integration planning after required work is complete. | [Day 4](docs/day-4-optional.md) |

The position agent needs a configured real LLM. Separately, `report.py` and `test_report.py` remain participant exercises: comparison and gate features are unfinished, and the matching `acceptance.py` stages start red. Preserve the practice fixtures and `policy.json`; don't replace them with an instructor solution. The use-case extension adds one bounded cause or constraint, not broad auto-trading.

## Keep the boundary visible

Selectable personas are teaching aids, **not authentication**:

- `scheduler` and `trader`: read/request and authorize Gulf gas nominations.
- `analyst`: Gulf gas read/request only.
- `other_desk`: North gas only.
- `guest`: no access.

`POS-GAS-1002` is healthy, `POS-GAS-1003` lacks confirmation, `POS-GAS-1004` has constrained storage, and `POS-GAS-2001` is cross-desk. More synthetic cases may be added.

Version **0.4.0** uses `artifacts\position.sqlite`; old `supply-trading.sqlite` state is preserved, not migrated or reused. The persisted simulated clock advances with wall time. Restarting the CLI or UI does not reset the deadline. Choose a fresh isolated `--state-dir` for a new 45-minute demo.

Use public synthetic content only. Requests and retrieved evidence go to your configured LLM and may incur charges. Don't add credentials, customer documents or internal decks. There is no real Endur, pipeline or Teams integration, and no autonomous external writes. Workshop completion is a verified learning slice, not production approval.

## Sources and license

Original workshop material is released under the [MIT license](LICENSE). Dependencies retain their licenses. This repo does not redistribute presentation assets.

- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Python workflow executors](https://learn.microsoft.com/agent-framework/workflows/executors?pivots=programming-language-python)
- [Function tools](https://learn.microsoft.com/agent-framework/agents/tools/function-tools?pivots=programming-language-python)
- [Structured outputs](https://learn.microsoft.com/agent-framework/agents/structured-outputs?pivots=programming-language-python)
- [GitHub Copilot repository instructions](https://docs.github.com/en/copilot/customizing-copilot/adding-repository-custom-instructions-for-github-copilot)
