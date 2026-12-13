"""
make_no_cost_copy.py - make a copy of the inventory spreadsheet with every
amount you paid removed.

What it does to the copy (the original file is never changed):
  - Removes the sheets that are about spending, sales and profit.
  - Inventory and Manga: removes Cost Basis, Cost / Card, Cost Quality, Est. Profit
    and Notes (the notes are mostly purchase records: prices, order numbers, sellers).
  - Set tabs: keeps the card checklist and copy counts; removes the sale/cost
    section and the cost columns.
  - Mega Heads: removes Recorded Cost, Cost Type and Notes.
  - Replaces any dollar amount still written anywhere (like "$170.57") with "[amount removed]".
  - Formulas are replaced by their results, so nothing points at deleted cells.

Run it from the terminal:
    python make_no_cost_copy.py
The copy is saved as VeeFriends_NoCosts_<date>.xlsx. Its name doesn't start with
"VeeFriends_Inventory", so the app keeps using your full spreadsheet.
"""

import re
from datetime import date

import openpyxl
from openpyxl.utils import get_column_letter

from data_loader import PROJECT_FOLDER, find_latest_file

# Sheets that are only about money: spending, sales, profit, lot pricing.
SHEETS_TO_REMOVE = [
    "Dashboard", "Set Summary", "Sales Log", "eBay Ledger", "Lot Planner", "Review Queue",
]
DOLLAR_AMOUNT = re.compile(r"-?\$\s?\d[\d,]*(?:\.\d+)?(?:\s?[kK]\b)?")


def number(value):
    """A cell value as a number (blank or text counts as 0)."""
    return value if isinstance(value, (int, float)) else 0


def remove_columns(ws, header_row, names):
    """Delete the columns whose heading (in header_row) is one of `names`,
    keeping each remaining column's width."""
    headings = {c.value: c.column for c in ws[header_row]}
    widths = {
        col: ws.column_dimensions[get_column_letter(col)].width
        for col in range(1, ws.max_column + 1)
    }
    doomed = sorted((headings[n] for n in names if n in headings), reverse=True)
    for col in doomed:
        ws.delete_cols(col)
    kept = [c for c in range(1, len(widths) + 1) if c not in doomed]
    for new_col, old_col in enumerate(kept, start=1):
        ws.column_dimensions[get_column_letter(new_col)].width = widths[old_col]
    # Dropdowns and color rules pointed at the old column letters, so drop them.
    ws.conditional_formatting = type(ws.conditional_formatting)()
    ws.data_validations.dataValidation = []
    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(ws.max_column)}{ws.max_row}"


def clean_card_sheet(ws, header_row=4):
    """Inventory and Manga: work out Est. Value (total) = each x Qty, then drop cost columns."""
    headings = {c.value: c.column for c in ws[header_row]}
    qty, each, total = headings["Qty"], headings["Est. Value (each)"], headings["Est. Value (total)"]
    for row in range(header_row + 1, ws.max_row + 1):
        each_value = ws.cell(row, each).value
        ws.cell(row, total).value = (
            number(each_value) * number(ws.cell(row, qty).value)
            if isinstance(each_value, (int, float)) else None
        )
    remove_columns(ws, header_row, ["Cost Basis", "Cost / Card", "Cost Quality", "Est. Profit", "Notes"])


def clean_set_sheet(ws):
    """Set tabs: keep the title and the checklist table (Card #, Name, In hand,
    In transit, Total)."""
    header_row = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Card #")
    # Total = In hand + In transit, and the TOTAL row adds up each column.
    first, last = header_row + 1, ws.max_row
    for row in range(first, last + 1):
        if str(ws.cell(row, 1).value).strip().upper() == "TOTAL":
            for col in (3, 4, 5):
                ws.cell(row, col).value = sum(number(ws.cell(r, col).value) for r in range(first, row))
            last = row
            break
        ws.cell(row, 5).value = number(ws.cell(row, 3).value) + number(ws.cell(row, 4).value)
    ws.delete_rows(last + 1, ws.max_row)           # anything under the table
    remove_columns(ws, header_row, [c.value for c in ws[header_row][5:]])   # F onward
    ws.delete_rows(2, header_row - 2)              # the sale/cost section above the table
    ws.freeze_panes = None


def clean_mega_heads(ws, header_row=5):
    """Mega Heads tab: Qty = 1 + extras, the "X of 25" count, then drop cost columns."""
    headings = {c.value: c.column for c in ws[header_row]}
    owned_col, qty_col = headings["Owned?"], headings["Qty"]
    extras_col = next(c for name, c in headings.items() if str(name).startswith("Extras"))
    owned = total = 0
    for row in range(header_row + 1, ws.max_row + 1):
        cell = ws.cell(row, qty_col)
        if isinstance(cell.value, str) and cell.value.startswith("="):
            cell.value = 1 + number(ws.cell(row, extras_col).value)
        owned += ws.cell(row, owned_col).value == "Yes"
        total += number(cell.value)
    # The summary cells at the top ("Unique owned", "Total cards").
    for row in ws.iter_rows(max_row=header_row - 1):
        for cell in row:
            if isinstance(cell.value, str) and cell.value.startswith("=COUNTIF"):
                cell.value = f"{owned} of 25"
            elif isinstance(cell.value, str) and cell.value.startswith("=SUM"):
                cell.value = total
    remove_columns(ws, header_row, ["Recorded Cost", "Cost Type", "Notes"])


def scrub_dollar_amounts(wb):
    """Replace dollar amounts written in text, and drop cell comments that mention them."""
    replaced = 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and DOLLAR_AMOUNT.search(cell.value):
                    cell.value = DOLLAR_AMOUNT.sub("[amount removed]", cell.value)
                    replaced += 1
                if cell.comment and "$" in cell.comment.text:
                    cell.comment = None
    return replaced


def leftover_formulas(wb):
    """Cells that still hold a formula (there should be none)."""
    return [
        f"{ws.title}!{c.coordinate}" for ws in wb.worksheets for row in ws.iter_rows()
        for c in row if isinstance(c.value, str) and c.value.startswith("=")
    ]


def main():
    source = find_latest_file()
    wb = openpyxl.load_workbook(source)

    for name in SHEETS_TO_REMOVE:
        if name in wb.sheetnames:
            del wb[name]
    for ws in wb.worksheets:
        if ws.title in ("Inventory", "Manga"):
            clean_card_sheet(ws)
        elif ws.title.startswith("Set - "):
            clean_set_sheet(ws)
        elif ws.title == "Mega Heads":
            clean_mega_heads(ws)
    replaced = scrub_dollar_amounts(wb)

    problems = leftover_formulas(wb)
    if problems:
        print("Stopped: these cells still have formulas:", problems[:10])
        return

    wb.properties.creator = None
    wb.properties.lastModifiedBy = None
    target = PROJECT_FOLDER / f"VeeFriends_NoCosts_{date.today():%m_%d_%y}.xlsx"
    wb.save(target)
    print(f"Read:  {source.name}")
    print(f"Saved: {target.name}")
    print(f"Sheets kept: {', '.join(wb.sheetnames)}")
    print(f"Other dollar amounts replaced: {replaced}")


if __name__ == "__main__":
    main()
