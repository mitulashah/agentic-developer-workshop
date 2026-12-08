# Lab 7, optional: finance analysis app

Labs 7 and 8 add a third, separate application: finance analysis over a ledger
of actual and budget amounts. Python does every calculation; each figure keeps
its formula and the source cells or rows it came from. A narrative can only
quote numbers that match a calculated figure. This lab runs entirely on local
Excel workbooks and needs no model, Azure or Power BI access. Lab 8 swaps in
Power BI through the Fabric IQ MCP server, Foundry IQ knowledge base context and
a Microsoft Foundry prompt agent through configuration.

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

Calculated figures:

| Figure | Formula |
|---|---|
| Revenue, COGS, Opex | Sum of the matching rows |
| Gross profit | Revenue - COGS |
| Gross margin | Gross profit / Revenue x 100, rounded half up to 0.1% |
| Operating income | Gross profit - Opex |
| Variance | Actual - Budget, and the change as a percent of the absolute budget |
| Trend | Change from the previous period, and the percent change |

Amounts in different currencies are never added together, and a figure with a
problem input is not calculated.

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

The summary still calculates Gas Trading revenue, COGS, gross profit and gross
margin, Crude Marketing revenue and Power Trading COGS and Opex. Figures that depend on a problem cell, including
every all-segments total, are listed as not calculated instead of being guessed.

**Exercise:** copy the workbook, open it in Excel, save it and load it again.
Excel stores calculated values for formulas when it saves, so the formula issue
disappears.

**Troubleshooting:** files written by scripts often store formulas without
values. Open and save them in Excel before loading.

## 4. Use the app

**Objective:** run analyses in the browser and trace figures.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab finance ui
```

Open `http://127.0.0.1:8503`. The app binds to loopback only; pass `--port` to
change the port.

**Expected:**

1. **Analyze** with the sample ledger shows the workbook name, value count and
   hash. Choose an analysis, period and scenario, then **Calculate**.
2. **Findings** lists the narrative. **Figures** shows every figure with its
   formula and source cells.
3. **Trace a figure** shows one figure's formula and the source rows behind it.
4. **Sample with data issues** shows the issues table and the figures that
   were not calculated.
5. **Upload** accepts your own `.xlsx` workbook in the ledger format.
6. **Download JSON** saves the same result the CLI produces.

**Troubleshooting:** if the port is in use, run with `--port 8504`.

## 5. Run local evaluations

**Objective:** measure calculation quality against expected results.
**Prerequisites:** step 1.

```powershell
python -m workshop_lab finance evaluate
```

**Expected:** exit code 0 and a report at `artifacts\finance\evaluation.json`
with 4 of 4 cases and 45 of 45 checks passing. The cases live in
`fixtures\finance-evals.json`:

| Case | Checks |
|---|---|
| `summary-q2-actual` | Figure values, input cells, citations that match the workbook, totals that equal their inputs, and a validated narrative. |
| `variance-q2` | Variance amounts and percents. |
| `trend-gas-revenue` | Period-over-period change. |
| `data-issues-q1` | Expected issues, figures that must be absent and figures that must still be calculated. |

The app's **Evaluations** tab runs the same cases.

**Exercise:** add a fifth case for the 2026-Q3 variance. Calculate the expected
values by hand from the workbook first, then run the evaluations.

**Troubleshooting:** a failing check lists the expected and actual values in the
report. Fix the workbook or the calculation; do not change an expected value
just to make a case pass.

## 6. Read the code

| File | Purpose |
|---|---|
| `src\workshop_lab\finance\sources.py` | Excel, Power BI (Fabric IQ MCP) and Foundry IQ adapters. |
| `src\workshop_lab\finance\calc.py` | Figures, formulas and source tracing. |
| `src\workshop_lab\finance\agent.py` | Narrative validation, rules narrative and Foundry prompt agent (Lab 8). |
| `src\workshop_lab\finance\evaluation.py` | Evaluation runner. |
| `src\workshop_lab\finance\ui.py` | Streamlit app. |
| `tests\test_finance.py` | Unit, adapter, CLI and UI tests. |

```powershell
python -m pytest tests\test_finance.py
```

Continue to [Lab 8](lab-8-optional.md) to connect Power BI, Foundry IQ and the
Foundry prompt agent.
