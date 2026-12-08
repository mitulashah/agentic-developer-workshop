from __future__ import annotations

from datetime import datetime
from pathlib import Path

PERIODS = ("2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4")
ACTUAL_PERIODS = PERIODS[:3]
TITLE = "Northwind Energy Trading (fictional) - FY2026 segment ledger, USD"

# (segment, account): (budget by quarter, actual by quarter)
LEDGER = {
    ("Gas Trading", "Revenue"): (
        (4_000_000, 4_200_000, 4_400_000, 4_600_000),
        (4_100_000, None, 4_500_000),
    ),
    ("Gas Trading", "COGS"): (
        (3_000_000, 3_150_000, 3_300_000, 3_450_000),
        (3_050_000, 3_060_000, 3_400_000),
    ),
    ("Gas Trading", "Opex"): ((500_000,) * 4, (480_000, 520_000, 510_000)),
    ("Power Trading", "Revenue"): (
        (6_000_000, 6_300_000, 6_600_000, 6_900_000),
        (5_800_000, 6_450_000, 6_700_000),
    ),
    ("Power Trading", "COGS"): (
        (4_800_000, 5_040_000, 5_280_000, 5_520_000),
        (4_700_000, 5_200_000, 5_350_000),
    ),
    ("Power Trading", "Opex"): ((700_000,) * 4, (690_000, 720_000, 705_000)),
    ("Crude Marketing", "Revenue"): (
        (3_000_000, 3_000_000, 3_100_000, 3_200_000),
        (2_900_000, 2_750_000, 3_150_000),
    ),
    ("Crude Marketing", "COGS"): (
        (2_550_000, 2_550_000, 2_635_000, 2_720_000),
        (2_480_000, 2_420_000, 2_690_000),
    ),
    ("Crude Marketing", "Opex"): ((300_000,) * 4, (310_000, 295_000, 305_000)),
}
# Gas Trading Q2 actual revenue is booked by two desks on separate rows.
SPLIT_ROWS = (
    ("Actual", "2026-Q2", "Gas Trading", "Revenue", 2_300_000, "USD", "Pipeline desk"),
    ("Actual", "2026-Q2", "Gas Trading", "Revenue", 1_950_000, "USD", "LNG desk"),
)
EDGE_ROWS = (
    ("Actual", "2026-Q1", "Gas Trading", "Revenue", 1_000_000, "USD", ""),
    ("Actual", "2026-Q1", "Gas Trading", "COGS", 700_000, "USD", ""),
    ("Actual", "2026-Q1", "Gas Trading", "Opex", "=E4*0.1", "USD", "Allocated"),
    ("Actual", "2026-Q1", "Power Trading", "Revenue", 2_000_000, "USD", ""),
    ("Actual", "2026-Q1", "Power Trading", "Revenue", 150_000, "EUR", "EU desk"),
    ("Actual", "2026-Q1", "Power Trading", "COGS", 1_500_000, "USD", ""),
    ("Actual", "2026-Q1", "Power Trading", "Opex", 200_000, "USD", ""),
    ("Actual", "2026-Q1", "Crude Marketing", "Revenue", 900_000, "USD", ""),
    ("Actual", "2026-Q1", "Crude Marketing", "COGS", None, "USD", "Awaiting close"),
    ("Actual", "2026-Q1", "Crude Marketing", "Opex", "n/a", "USD", ""),
)
HEADERS = ("Scenario", "Period", "Segment", "Account", "Amount", "Currency", "Note")
FIXED_TIME = datetime(2026, 11, 2, 9, 0, 0)


def ledger_rows() -> list[tuple]:
    rows: list[tuple] = []
    for (segment, account), (budget, actual) in LEDGER.items():
        for period, amount in zip(PERIODS, budget, strict=True):
            rows.append(("Budget", period, segment, account, amount, "USD", ""))
        for period, amount in zip(ACTUAL_PERIODS, actual, strict=True):
            if amount is not None:
                rows.append(("Actual", period, segment, account, amount, "USD", ""))
    rows.extend(SPLIT_ROWS)
    accounts = ("Revenue", "COGS", "Opex")
    return sorted(rows, key=lambda r: (r[0] != "Actual", r[1], r[2], accounts.index(r[3])))


def _write(path: Path, rows: list[tuple] | tuple) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Ledger"
    sheet["A1"] = TITLE
    sheet["A1"].font = Font(bold=True)
    sheet.append([])
    sheet.append(list(HEADERS))
    for cell in sheet[3]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(list(row))
    for row in sheet.iter_rows(min_row=4, min_col=5, max_col=5):
        row[0].number_format = "#,##0"
    for column, width in zip("ABCDEFG", (10, 10, 18, 10, 14, 10, 16), strict=True):
        sheet.column_dimensions[column].width = width
    workbook.properties.creator = "workshop"
    workbook.properties.created = FIXED_TIME
    workbook.properties.modified = FIXED_TIME
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def write_sample_workbooks(directory: Path) -> list[Path]:
    """Write the synthetic ledger and the data-quality workbook."""

    return [
        _write(directory / "northwind-fy2026.xlsx", ledger_rows()),
        _write(directory / "northwind-data-issues.xlsx", EDGE_ROWS),
    ]
