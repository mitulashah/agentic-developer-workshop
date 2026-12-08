# Trading Analytics & Research lab

Build and inspect a **read-only research agent** for a fictional energy trading
desk. Ask how weather, market disclosures, ERCOT observations and operational
positions relate; inspect the evidence before trusting the answer.

**The model is real; the default sources are synthetic.** Microsoft Agent
Framework calls your configured v1 Chat Completions endpoint. PDF research,
Snowflake, RightAngle, weather, financials and ERCOT adapters are independently
swappable. Explicit live mode must fail honestly when unavailable, never quietly
substitute demo evidence. There is no trade execution, nomination submission,
ETRM write or money movement in this research application.

## Start here

**Objective:** install the lab and inspect source availability without needing
model credentials. **Prerequisites:** Git, Python 3.11–3.14 (3.12 recommended),
PowerShell and permission to install packages.

```powershell
git clone https://github.com/mitulashah/agentic-developer-workshop.git
Set-Location agentic-developer-workshop
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,ui,research]'
Copy-Item .env.example .env
python -m workshop_lab research status
python -m workshop_lab research search snowflake "gas" --limit 3
python -m workshop_lab research evaluate --out artifacts\research\baseline.json
```

**Expected:** source status exposes simulated/live mode and availability; search
returns a limited set of evidence with provenance; local evaluation writes a report.
The research document library is empty until you ingest a document.
Neither search nor local evaluation proves real inference.
**Troubleshooting:** if activation is blocked, use
`.\.venv\Scripts\python.exe` for each Python command. Missing PDF support requires
the `research` extra. See [setup](docs/setup.md) for model configuration, live
sources and dependency-lock caveats.

For a genuine agent call, edit `.env` locally:

```dotenv
LLM_ENDPOINT=https://your-approved-endpoint.example/v1/
LLM_MODEL=your-model-or-deployment
LLM_API_KEY=replace-with-your-key
```

The endpoint must support function tools and structured output. Keep keys
server-side; a Foundry project URL is not this inference endpoint.

```powershell
python -m workshop_lab research preflight
python -m workshop_lab research ask "Compare Gulf gas position evidence with weather and ERCOT demand; cite sources and explain time and unit mismatches."
python -m workshop_lab research ui
```

**Expected:** a successful ask returns an answer, cited evidence, source/tool
activity and limitations. Missing configuration or failed inference is an error,
not an offline answer. The UI is local; follow the URL printed by the launcher.
Use only public or synthetic content: questions and retrieved evidence may be
sent to your configured model and incur charges.

## Follow the guided lab

The full lab runs 2.5 days. Work through the labs in order.

| Lab | Required outcome | Guide |
|---|---|---|
| 1 | Install, inspect source contracts, ingest a public PDF, compare SQL/ETRM and public evidence, observe one configured model call when available. | [Lab 1](docs/lab-1.md) |
| 2 | Copilot comparison/gate practice, then start one small, well-scoped research improvement. | [Lab 2](docs/lab-2.md) |
| 3, required | Complete the improvement, evaluate locally, inspect telemetry and run the feedback-to-human-approved improvement loop. | [Lab 3](docs/lab-3.md) |
| 4, optional | Explore real Foundry SDK hosting; consider future IQ/cloud evaluation without making them blockers. | [Lab 4](docs/lab-4-optional.md) |
| 5, optional | Run the two-document contract comparison app and its local evaluations. | [Lab 5](docs/lab-5-optional.md) |
| 6, optional | Swap in Azure Document Intelligence or Content Understanding extraction and a Foundry prompt agent reviewer. | [Lab 6](docs/lab-6-optional.md) |
| 7, optional | Run the finance analysis app over Excel workbooks, trace every figure to its cells and run its local evaluations. | [Lab 7](docs/lab-7-optional.md) |
| 8, optional | Swap in a Power BI semantic model through the Fabric IQ MCP server, Foundry IQ context and a Foundry prompt agent narrative. | [Lab 8](docs/lab-8-optional.md) |

Each guide includes objectives, prerequisites, commands, observable outcomes and
troubleshooting. See also [architecture](docs/architecture.md),
[task briefs](docs/task-briefs.md), [UI](docs/ui.md) and
[handoff template](docs/handoff-template.md).

## Commands and state

`python -m workshop_lab research <command>` and `workshop-research <command>`
address the same application:

```text
status [--state-dir PATH]
search SOURCE QUERY [--state-dir PATH] [--limit N]
ingest PATH [--state-dir PATH]
ask QUESTION [--state-dir PATH]
evaluate [--state-dir PATH] [--live] [--out PATH]
ui [--state-dir PATH]
serve [--state-dir PATH]
preflight
```

The guided [improvement loop](docs/lab-3.md#5-close-the-continuous-improvement-loop)
also provides `feedback`, `curate`, `candidate`, `compare`, `promote`, `rollback`,
`improvement-status` and `improvement-export`. Candidate comparison needs genuine
inference over frozen identical evidence; promotion is an explicit human decision,
not autonomous self-editing or permission to trade.

The optional contract comparison app (Labs 5 and 6) is a separate application:
`python -m workshop_lab contracts <command>` or `workshop-contracts <command>`
with `extract`, `compare`, `evaluate`, `agent-create`, `sample-pdfs` and `ui`.
Install it with `pip install -e ".[contracts]"`; its state defaults to
`artifacts\contracts`.

The optional finance analysis app (Labs 7 and 8) is also separate:
`python -m workshop_lab finance <command>` or `workshop-finance <command>`
with `load`, `analyze`, `context`, `evaluate`, `agent-create`,
`sample-workbooks` and `ui`. Install it with `pip install -e ".[finance]"`; its
state defaults to `artifacts\finance`.

Default research state is **`artifacts\research`**, separate from legacy
`position.sqlite`, `supply-trading.sqlite` and `lab.sqlite`. Local ingestion,
indexes, evaluation reports and telemetry are allowed research artifacts;
read-only means no operational-system mutations, not no local files.
Completed runs, feedback, curated cases, candidate versions and comparison
receipts are local research state. Tuning cases stay separate from evaluation.

## Evidence, not trading advice

- Demo records are synthetic, dated examples, not current market evidence.
  Inspect observation and retrieval timestamps separately; retrieval today does
  not make an old observation fresh.
- Preserve source, provider, mode, evidence ID, units and citation. PDF page
  citations describe extracted text; image-only PDFs have no OCR in this lab.
- Fixed SQL templates are not arbitrary SQL execution. RightAngle is a
  read-only adapter boundary, not a bundled production ETRM connection.
- Do not equate MMBtu, MW, MWh, temperatures and financial dollars, invent density
  conversions, or infer causal trading signals from coincident observations.
- Protocol smoke tests and doubles verify plumbing. Local deterministic evals
  verify controls. Real inference and Azure-deployed verification require
  separate observed calls; neither has been established merely by these docs.

## Preserved participant and legacy work

`report.py`, `test_report.py`, `acceptance.py`, `policy.json` and existing practice
fixtures remain unfinished comparison/gate exercises. Their acceptance starts
**red by design**. Do not weaken checks or add instructor solutions. Generic
practice reports are not research model-quality measurements.

The earlier Supply & Trading Position Exception application and its commands
remain compatibility material, not this lab's primary scenario. Preserve its
approval, atomicity, access, clock and recovery controls and its distinct state.
Research neither invokes its submission path nor replaces those controls.

## References and license

Original workshop material is [MIT licensed](LICENSE); dependencies and public
source documents retain their own licenses. Do not redistribute private decks.

- [Microsoft Agent Framework](https://github.com/microsoft/agent-framework)
- [Agent function tools](https://learn.microsoft.com/agent-framework/agents/tools/function-tools?pivots=programming-language-python)
- [Structured output](https://learn.microsoft.com/agent-framework/agents/structured-outputs?pivots=programming-language-python)
- [Foundry Agent Service](https://learn.microsoft.com/azure/ai-foundry/agents/overview)
- [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/)
