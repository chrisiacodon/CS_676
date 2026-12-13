"""
template.py - a simple, standard spreadsheet anyone can fill in (by hand or
with an AI assistant) and import into the app to see their own collection.

build_template()  -> the template as Excel file bytes, for the download button
load_template()   -> reads a filled-in template (.xlsx), a .csv, or pasted
                     CSV text, and returns a cards table the app understands

The template has no cost columns on purpose: what someone paid stays private.
"""

import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from data_loader import RARITY_ORDER, SETS_IN_PROJECT, clean_serial, rarity_from_print_run

SHEET_NAME = "My Cards"

# Template heading -> (name used in the app's code, explanation for the person filling it in)
COLUMNS = {
    "Set": ("set_name", "Required. 2025 Topps Chrome or 2026 Topps Chrome (Sapphire counts as 2026)."),
    "Character": ("character", "Required. The VeeFriends character, e.g. Gary Bee."),
    "Card #": ("card_number", "The number on the back, e.g. 55 or OSS-1."),
    "Card Type": ("card_type", "Pick from the list. Blank = Base, or Parallel / Refractor if Parallel is filled."),
    "Parallel": ("parallel", "The color or finish, e.g. Gold Refractor. Blank for a base card."),
    "Serial": ("serial", "The stamped number, e.g. 12/99. Blank if not numbered."),
    "Print Run": ("print_run", "How many exist, e.g. 99. Blank = taken from Serial."),
    "Grade": ("grade", "Raw if not graded, or e.g. PSA 10, CGC 9.5."),
    "Quantity": ("quantity", "How many copies you have. Blank = 1."),
    "Plan": ("plan", "Keep (PC), Sell, Evaluate or Grade candidate. Blank = Evaluate."),
    "Date Added": ("purchase_date", "When you got it, e.g. 2026-11-24. Optional."),
}

CARD_TYPES = ["Base", "Parallel / Refractor", "Insert", "Short Print", "Original Sketch",
              "Black Cat Eye Variation", "Manga", "Autograph", "Graded"]
GRADES = ["Raw", "PSA 10", "PSA 9", "CGC 10", "CGC 9.5", "CGC 9", "BGS 9.5"]
PLANS = ["Keep (PC)", "Sell", "Evaluate", "Grade candidate"]

EXAMPLES = [
    ["2026 Topps Chrome", "Gary Bee", "1", "Base", "", "", "", "Raw", 2, "Keep (PC)", "2026-11-24"],
    ["2025 Topps Chrome", "Confident Cobra", "55", "Parallel / Refractor",
     "Gold Refractor", "24/50", "", "PSA 10", 1, "Sell", ""],
]

AI_PROMPT = f"""I collect VeeFriends Topps Chrome trading cards. Please turn my cards (listed or pictured below) into a table with one row per different card, using exactly these columns in this order:

{", ".join(COLUMNS)}

Rules:
- Set must be "2025 Topps Chrome" or "2026 Topps Chrome".
- Card Type must be one of: {", ".join(CARD_TYPES)}.
- Grade is "Raw" unless the card is in a graded slab (then e.g. "PSA 10").
- Plan is one of: {", ".join(PLANS)}. Use Evaluate if I didn't say.
- If I have several copies of the same card, use one row and put the count in Quantity.
- If you aren't sure of a value, leave it blank rather than guessing.
- Do not include prices or what I paid.

Give the result as CSV text in one code block, with the header row first.

My cards:
"""


def build_template():
    """Make the template workbook and return it as bytes."""
    book = Workbook()

    # --- Sheet 1: where the cards go -------------------------------------
    sheet = book.active
    sheet.title = SHEET_NAME
    sheet.append(list(COLUMNS))
    header_fill = PatternFill("solid", fgColor="1F4E79")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    widths = [20, 24, 9, 24, 26, 10, 10, 12, 10, 18, 13]
    for column, width in zip("ABCDEFGHIJK", widths):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"

    # Dropdown lists. Grade allows typing other grades too (no error box).
    for column, choices, strict in [("A", SETS_IN_PROJECT, True), ("D", CARD_TYPES, True),
                                    ("H", GRADES, False), ("J", PLANS, True)]:
        rule = DataValidation(type="list", formula1='"' + ",".join(choices) + '"',
                              allow_blank=True, showErrorMessage=strict)
        rule.add(f"{column}2:{column}2000")
        sheet.add_data_validation(rule)

    # --- Sheet 2: instructions, examples and the AI prompt --------------
    info = book.create_sheet("Instructions")
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 95
    lines = [
        ("VeeFriends collection template", ""),
        ("", ""),
        ("How to use", "1. Fill in the 'My Cards' sheet: one row per different card."),
        ("", "2. Or let an AI fill it in: copy the prompt below into an AI chat, then add "
             "your card list or photos."),
        ("", "3. Paste the AI's rows into 'My Cards' (or paste them into the app directly)."),
        ("", "4. In the app, open 'Import a spreadsheet' in the sidebar and upload this file."),
        ("", ""),
        ("Columns", ""),
        *[(name, help_text) for name, (_, help_text) in COLUMNS.items()],
        ("", ""),
        ("Examples", "These are only examples. Don't copy them into 'My Cards' unless you own them."),
        *[("", " | ".join(str(v) if v != "" else "(blank)" for v in row)) for row in EXAMPLES],
        ("", ""),
        ("AI prompt", AI_PROMPT),
    ]
    for label, text in lines:
        info.append([label, text])
    info["A1"].font = Font(bold=True, size=14)
    for row in info.iter_rows():
        row[0].font = Font(bold=True)
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
        row[0].alignment = Alignment(vertical="top")

    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def is_template(file_bytes):
    """True if an Excel file is the template (has a 'My Cards' sheet)."""
    try:
        return SHEET_NAME in pd.ExcelFile(io.BytesIO(file_bytes)).sheet_names
    except ValueError:
        return False


def _standard_set_name(text):
    """Turn 'topps chrome 2026', '2026 Topps Chrome Sapphire', etc. into a project set name."""
    words = str(text).lower()
    if "chrome" in words:
        for year in ("2025", "2026"):
            if year in words:
                return f"{year} Topps Chrome"
    return None


def load_template(file_bytes=None, text=None, filename=""):
    """Read a filled-in template, a CSV file, or pasted CSV text.

    Returns (cards, problems): the cards table in the same shape the app uses
    for the main inventory, and a list of plain-English notes about rows that
    were skipped.
    """
    if text is not None:
        # AIs often wrap CSV in ``` fences: drop those lines.
        text = "\n".join(line for line in text.strip().splitlines()
                         if not line.strip().startswith("```"))
        raw = pd.read_csv(io.StringIO(text), dtype=str, skipinitialspace=True)
    elif filename.lower().endswith(".csv"):
        raw = pd.read_csv(io.BytesIO(file_bytes), dtype=str, skipinitialspace=True)
    else:
        raw = pd.read_excel(io.BytesIO(file_bytes), sheet_name=SHEET_NAME, dtype=str)

    # Match headings even if the case or spacing is a little different.
    wanted = {name.lower().replace(" ", ""): name for name in COLUMNS}
    raw.columns = [wanted.get(str(c).strip().lower().replace(" ", ""), str(c).strip())
                   for c in raw.columns]
    missing = [name for name in ("Set", "Character") if name not in raw.columns]
    if missing:
        raise ValueError(f"Missing column(s): {', '.join(missing)}. "
                         f"The first row must be the headings: {', '.join(COLUMNS)}.")
    for name in COLUMNS:
        if name not in raw.columns:
            raw[name] = None

    df = raw[list(COLUMNS)].rename(columns={k: v[0] for k, v in COLUMNS.items()})
    df = df.apply(lambda col: col.str.strip() if col.dtype == object else col)
    df = df.replace("", None)
    df["row"] = df.index + 2     # the row number as seen in Excel (row 1 is headings)
    df = df.dropna(how="all", subset=[v[0] for v in COLUMNS.values()])

    problems = []
    df["set_name"] = df["set_name"].map(lambda s: _standard_set_name(s) if pd.notna(s) else None)
    no_set = df["set_name"].isna()
    no_character = df["character"].isna()
    for _, card in df[no_set | no_character].iterrows():
        reason = "no character" if pd.isna(card["character"]) else "set isn't 2025 or 2026 Topps Chrome"
        problems.append(f"Row {card['row']} skipped: {reason}.")
    df = df[~no_set & ~no_character].copy()

    # Fill in sensible defaults.
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(1).astype(int)
    df["serial"] = df["serial"].apply(clean_serial)
    from_serial = df["serial"].str.extract(r"/\s*(\d+)")[0]
    df["print_run"] = pd.to_numeric(df["print_run"].fillna(from_serial), errors="coerce").astype("Int64")
    df["card_type"] = df["card_type"].fillna(
        df["parallel"].notna().map({True: "Parallel / Refractor", False: "Base"}))
    df["grade"] = df["grade"].fillna("Raw")
    df["plan"] = df["plan"].fillna("Evaluate")
    df["parallel"] = df["parallel"].fillna("")
    df["purchase_date"] = pd.to_datetime(df["purchase_date"], errors="coerce")

    # The columns the rest of the app expects.
    df["id"] = "ROW-" + df["row"].astype(str)
    df["record_type"] = "Single"
    df["status"] = "Owned"
    df["section"] = ""
    for col in ["set_name", "card_type", "character", "parallel", "grade", "status", "plan", "section"]:
        df[col] = df[col].astype("string")
    df["card_number"] = df["card_number"].astype("string")
    df["rarity"] = pd.Categorical(df["print_run"].apply(rarity_from_print_run),
                                  categories=RARITY_ORDER, ordered=True)
    return df.drop(columns="row").reset_index(drop=True), problems


if __name__ == "__main__":
    # python template.py  ->  saves the template next to this file, to look at.
    from pathlib import Path
    out = Path(__file__).parent / "VeeFriends_Collection_Template.xlsx"
    out.write_bytes(build_template())
    print(f"Saved {out.name}")
