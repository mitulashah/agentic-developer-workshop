# Lab 8, optional: finance analysis app and agent

Labs 8 and 9 build a finance analysis app over a ledger of actual and budget
amounts. Each calculated figure shows its formula and the source cells or rows
it came from. A Microsoft Foundry prompt agent named `finance-analyst` writes
the narrative: it summarizes the figures and the differences between actual,
budget and prior periods, and every number it states must match a figure it
cites. Lab 9 swaps in Power BI through the Fabric IQ MCP server and Foundry IQ
knowledge base context through configuration.

This lab reads local Excel workbooks. Steps 1 to 3 and 6 run without Azure.
Steps 4 and 5 use the agent and need a Microsoft Foundry project with a
deployed chat model that supports structured outputs, and `az login` with the
**Azure AI User** role on the project. Model calls may incur charges.

The sample workbooks in `fixtures\finance` describe a fictional company,
Northwind Energy Trading. All amounts are synthetic.

## Ledger format

Each source provides rows with six columns:

| Column | Example |
|---|---|
| Scenario | `Actual` or `Budget` |
| Period | `2026-Q2` |
| Segment | `Gas Trading` |
| Account | `Revenue`, `COGS` or `Opex` |
| Amount | `2300000` |
| Currency | `USD` |

In Excel the header row can be anywhere in the first 10 rows of the sheet named
by `FINANCE_SHEET` (default `Ledger`). Other columns, such as notes, are
ignored. Several rows for the same scenario, period, segment and account are
added together.

Amounts in different currencies are never added together.

## 1. Install and run a summary

**Objective:** calculate a period summary and trace a figure to its cells.
**Prerequisites:** Lab 1 setup (virtual environment and `.env`).

```powershell
python -m pip install -c requirements.lock -e '.[dev,ui,finance]'
python -m workshop_lab finance analyze summary --period 2026-Q2 --out artifacts\finance\q2-summary.json
```

`workshop-finance analyze summary ...` is the same command.

**Expected:** JSON with 24 figures, the source facts they use and a rules
narrative. For 2026-Q2 actuals:

| Segment | Revenue | Gross margin | Operating income |
|---|---|---|---|
| Crude Marketing | USD 2,750,000 | 12.0% | USD 35,000 |
| Gas Trading | USD 4,250,000 | 28.0% | USD 670,000 |
| Power Trading | USD 6,450,000 | 19.4% | USD 530,000 |
| All segments | USD 13,450,000 | 20.6% | USD 1,235,000 |

Gas Trading revenue has the formula
`northwind-fy2026.xlsx:Ledger!E16 + northwind-fy2026.xlsx:Ledger!E17`: two rows
(2,300,000 and 1,950,000) added together.

**Exercise:** open `fixtures\finance\northwind-fy2026.xlsx`, find rows 16 and
17 and confirm the Gas Trading revenue. Then follow the gross margin figure's
`inputs` in the JSON back to the same cells.

**Troubleshooting:** `Period '...' not found` lists the periods in the
workbook. Budget covers 2026-Q1 to Q4; actuals cover Q1 to Q3. `Workbook not
found` paths are relative to the current directory.

## 2. Compare actual with budget and view a trend

**Objective:** run the other two analyses.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab finance analyze variance --period 2026-Q2
python -m workshop_lab finance analyze trend --segment "Gas Trading" --metric revenue
```

**Expected:**

- Variance: Gas Trading revenue USD 50,000 (1.2%) and operating income
  USD 120,000 (21.8%) above budget; Crude Marketing operating income
  USD -115,000 (-76.7%) below budget.
- Trend: Gas Trading revenue up USD 150,000 (3.7%) in 2026-Q2 and USD 250,000
  (5.9%) in 2026-Q3.

**Troubleshooting:** `--metric` accepts `revenue`, `cogs`, `gross_profit`,
`opex` and `operating_income`. Segment names must match the workbook exactly.

## 3. Handle data issues

**Objective:** see how incomplete or inconsistent data is reported.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab finance load --workbook fixtures\finance\northwind-data-issues.xlsx
python -m workshop_lab finance analyze summary --period 2026-Q1 --workbook fixtures\finance\northwind-data-issues.xlsx
```

**Expected:** four data issues, each with its cell:

| Issue | Cell |
|---|---|
| Formula with no calculated value (Gas Trading Opex) | `Ledger!E6` |
| Rows in EUR and USD (Power Trading Revenue) | `Ledger!E7`, `Ledger!E8` |
| Blank amount (Crude Marketing COGS) | `Ledger!E12` |
| `n/a` amount (Crude Marketing Opex) | `Ledger!E13` |

Figures that depend on a problem cell, including every all-segments total, are
listed as not calculated.

**Exercise:** copy the workbook, open it in Excel, save it and load it again.
Excel stores calculated values for formulas when it saves, so the formula issue
disappears.

**Troubleshooting:** files written by scripts often store formulas without
values. Open and save them in Excel before loading.

## 4. Create the analysis agent

**Objective:** create the `finance-analyst` prompt agent in your Foundry
project and use it to summarize a variance analysis.
**Prerequisites:** step 1 and the Foundry project described above.

Add the settings to `.env`, or set them in the current shell:

```powershell
$env:FOUNDRY_PROJECT_ENDPOINT = 'https://your-resource.services.ai.azure.com/api/projects/your-project'
$env:FINANCE_AGENT_MODEL = 'your-model-deployment'
python -m workshop_lab finance agent-create
python -m workshop_lab finance analyze variance --period 2026-Q2 --reviewer foundry
```

**Expected:** `agent-create` prints `{"name": "finance-analyst", "version": "1",
"knowledge_base": false}`; running it again creates a new version.
`FINANCE_AGENT_NAME` changes the agent name.

The analysis has a narrative with `reviewer: "foundry-agent"`, the agent name,
a summary of how actuals differ from budget, and findings that each list the
figure IDs they rely on. Every number in the narrative matches a figure it
cites. If the agent states a number that is not a calculated figure, cites an
unknown figure ID or returns text that is not JSON, the command stops with
`Narrative failed validation: ...` and nothing is saved.

**Troubleshooting:** `Set FINANCE_AGENT_MODEL` or `Set FOUNDRY_PROJECT_ENDPOINT`
names the missing setting. `Agent creation failed: HttpResponseError` usually
means a role or deployment name is wrong. `Agent call failed` means the project
endpoint, agent name or sign-in is wrong.

## 5. Use the app

**Objective:** run analyses in the browser, with the agent summarizing the
results, and trace figures.
**Prerequisites:** step 4. Without step 4 the app writes a rules narrative.

```powershell
python -m workshop_lab finance ui
```

Open `http://127.0.0.1:8503`. The app binds to loopback only; pass `--port` to
change the port.

The UI runs on your machine. Workbook loading and calculations stay local;
your Entra sign-in calls the Foundry agent for the narrative.
To host the UI in Azure instead, first complete the
[Azure preparation](setup.md#optional-azure-deployment), publish with
`azd deploy finance-agent`, then run `python deploy\ui.py finance`.
The optional UI project reads the root subscription, region, Foundry project
ID and model deployment and prints its URL. `azd down --purge` removes both
deployment paths.

**Expected:**

1. **Analyze** with the sample ledger shows the workbook name and value count.
   Choose an analysis, period and scenario, then **Calculate**.
2. **Findings** shows the agent's summary and findings with the figures each
   finding cites. The caption reads **Narrative: Foundry agent**.
   **Figures** shows every figure and its value.
3. **Calculation details** shows each figure's formula and source cells, and
   **Trace a figure** shows the source rows behind one figure.
4. **Sample with data issues** shows the issues table and the figures that
   were not calculated.
5. **Upload** accepts your own `.xlsx` workbook in the ledger format.
6. **Processing options** > **Narrative: Rules** writes the narrative without
   the agent. It is the default when `FOUNDRY_PROJECT_ENDPOINT` is not set.
7. **Export** > **Download JSON** saves the same result the CLI produces.

**Troubleshooting:** if the port is in use, run with `--port 8504`. `Agent call
failed` means the agent doesn't exist in the project set by
`FOUNDRY_PROJECT_ENDPOINT`; run step 4, or choose **Narrative: Rules**.

## 6. Run local evaluations

**Objective:** measure calculation quality against expected results.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab finance evaluate
```

**Expected:** exit code 0 and a report at `artifacts\finance\evaluation.json`
with 4 of 4 cases and 45 of 45 checks passing. The cases live in
`fixtures\finance-evals.json`.

**Exercise:** add a fifth case for the 2026-Q3 variance. Calculate the expected
values by hand from the workbook first, then run the evaluations.

**Troubleshooting:** a failing check lists the expected and actual values in the
report. Fix the workbook or the calculation, not the expected value.

## 7. Read the code

| File | Purpose |
|---|---|
| `src\workshop_lab\finance\sources.py` | Excel, Power BI (Fabric IQ MCP) and Foundry IQ adapters. |
| `src\workshop_lab\finance\calc.py` | Figures, formulas and source tracing. |
| `src\workshop_lab\finance\agent.py` | Prompt agent creation, rules narrative and narrative validation. |
| `src\workshop_lab\finance\evaluation.py` | Evaluation runner. |
| `src\workshop_lab\finance\ui.py` | Streamlit app. |
| `tests\test_finance.py` | Unit, adapter, CLI and UI tests. |

```powershell
python -m pytest tests\test_finance.py
```

Continue to [Lab 9](lab-9-optional.md) to connect Power BI and Foundry IQ,
evaluate the agent from the local app. Azure UI hosting is optional.
