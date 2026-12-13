"""
data_loader.py - loads the VeeFriends inventory spreadsheet and cleans it.

Every other part of the app (the Streamlit pages, the charts, the LLM)
gets its data from load_inventory() in this file, so the cleaning
rules live in one place.

Run this file by itself to see a quick summary:
    python data_loader.py
"""

from pathlib import Path

import pandas as pd

# The project folder (the folder this file is in).
PROJECT_FOLDER = Path(__file__).parent

# Inventory spreadsheets are named like VeeFriends_Inventory_lastupdate11_24_26.xlsx.
# The * means "anything here", so any date in the name matches.
FILE_PATTERN = "VeeFriends_Inventory*.xlsx"


def find_latest_file():
    """Return the most recently saved inventory spreadsheet in the project
    folder, or None if there isn't one.

    To update the app, save the new spreadsheet into the project folder.
    The old one can stay; the newest file is used.
    """
    files = list(PROJECT_FOLDER.glob(FILE_PATTERN))
    if not files:
        return None
    return max(files, key=lambda f: f.stat().st_mtime)  # st_mtime = last saved time

# On the "Inventory" sheet, rows 1-3 are a title and notes.
# The real column headers are on row 4, which pandas counts as row 3
# (pandas starts counting at 0).
HEADER_ROW = 3

# Spreadsheet column name  ->  short, simple name we use in code.
# Columns not listed here are dropped and never reach the app or the LLM.
# That includes every cost column (Cost Basis, Cost / Card, Cost Quality)
# and Notes (the notes often mention prices), because costs stay private.
COLUMN_NAMES = {
    "ID": "id",
    "Record Type": "record_type",
    "Product Line": "set_name",
    "Card Type": "card_type",
    "Character": "character",
    "Card #": "card_number",
    "Parallel / Description": "parallel",
    "Serial": "serial",
    "Print Run": "print_run",
    "Grade": "grade",
    "Qty": "quantity",
    "Status": "status",
    "Plan": "plan",
    "Purchase Date": "purchase_date",
    "Section": "section",
}

# Some sets are written more than one way in the spreadsheet.
# Old name  ->  the name we group it under.
SET_NAME_MERGES = {
    "2026 Topps Chrome Sapphire": "2026 Topps Chrome",
    "Super Stickers Spectacular Series": "Super Stickers",
}

# The project focuses on these sets only. Other products are left out.
SETS_IN_PROJECT = ["2025 Topps Chrome", "2026 Topps Chrome"]


def rarity_from_print_run(print_run):
    """Turn a print run (how many copies exist) into a rarity label.

    Fewer copies = rarer. A card with no print run is unnumbered.
    """
    if pd.isna(print_run):
        return "Unnumbered"
    if print_run == 1:
        return "1/1"
    if print_run <= 10:
        return "Ultra Rare (/10 or less)"
    if print_run <= 50:
        return "Very Rare (/11 to /50)"
    if print_run <= 250:
        return "Rare (/51 to /250)"
    return "Numbered (/251 or more)"


# The rarity labels from rarest to most common, so charts list them in order.
RARITY_ORDER = [
    "1/1",
    "Ultra Rare (/10 or less)",
    "Very Rare (/11 to /50)",
    "Rare (/51 to /250)",
    "Numbered (/251 or more)",
    "Unnumbered",
]


def clean_serial(serial):
    """Make serial numbers look the same: '03/5' becomes '3/5'.

    'Unnumbered' or a blank cell becomes empty (None).
    """
    if pd.isna(serial) or str(serial).strip().lower() == "unnumbered":
        return None
    text = str(serial).strip()
    if "/" in text:
        number, total = text.split("/", 1)
        if number.strip().isdigit():
            return f"{int(number)}/{total.strip()}"
    return text


def load_inventory(path=None):
    """Read the Inventory sheet and return two tables:

    cards     - one row per single card (IDs starting with VF-)
    purchases - boxes, lots, sets and bulk lots (IDs starting with LOT- or BULK-).
                Used for purchase history (what was bought or opened, and when).
    """
    if path is None:
        path = find_latest_file()
        if path is None:
            raise FileNotFoundError(f"No {FILE_PATTERN} file in {PROJECT_FOLDER}")
    raw = pd.read_excel(path, sheet_name="Inventory", header=HEADER_ROW)

    # Keep only the columns we need, with the simple names.
    df = raw[list(COLUMN_NAMES)].rename(columns=COLUMN_NAMES)

    # Section heading rows (like "ORIGINAL SKETCHES") have no ID - drop them.
    df = df[df["id"].notna()].copy()
    df["id"] = df["id"].astype(str).str.strip()

    # Text columns: remove extra spaces at the start and end.
    for col in ["set_name", "card_type", "character", "parallel", "grade", "status", "plan", "section"]:
        df[col] = df[col].astype("string").str.strip()

    # Group set names that mean the same set.
    df["set_name"] = df["set_name"].replace(SET_NAME_MERGES)

    # This project covers only the Topps Chrome sets.
    df = df[df["set_name"].isin(SETS_IN_PROJECT)].copy()

    # Numbers and dates: make sure pandas treats them as numbers and dates.
    df["card_number"] = df["card_number"].astype("string")
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(int)
    df["print_run"] = pd.to_numeric(df["print_run"], errors="coerce").astype("Int64")
    df["purchase_date"] = pd.to_datetime(df["purchase_date"], errors="coerce")

    # Split into single cards and box/lot purchases.
    is_card = df["id"].str.startswith("VF-")
    cards = df[is_card].copy()
    purchases = df[~is_card].copy()

    # Extra columns for single cards.
    cards["serial"] = cards["serial"].apply(clean_serial)
    cards["rarity"] = cards["print_run"].apply(rarity_from_print_run)
    cards["rarity"] = pd.Categorical(cards["rarity"], categories=RARITY_ORDER, ordered=True)

    return cards.reset_index(drop=True), purchases.reset_index(drop=True)


def _table_below_header(sheet, first_heading):
    """Find the row whose first cell is `first_heading` (like "Card #"),
    use it as the column headings, and return the rows under it.
    Returns None if the sheet has no such row.
    """
    first_column = sheet.iloc[:, 0].astype(str).str.strip()
    matches = sheet.index[first_column == first_heading]
    if len(matches) == 0:
        return None
    header_row = matches[0]
    table = sheet.iloc[header_row + 1:].copy()
    table.columns = [str(c).strip() for c in sheet.iloc[header_row]]
    return table


def load_set_checklists(path=None):
    """Read the insert-set checklist tabs and return one row per card:

    set_name, card_number, name, copies, owned (True/False)

    Every tab named "Set - <name>" is a checklist (for example "Set - Chalkboard").
    Its "In hand" column counts spare copies for building sets to sell, so
    personal-collection copies are left out. If there is also a tab named just
    "<name>" (like "Mega Heads") with an "Owned?" column, a card marked "Yes"
    there counts as owned too.
    """
    if path is None:
        path = find_latest_file()
    sheets = pd.read_excel(path, sheet_name=None, header=None)  # every tab at once

    rows = []
    for tab_name, sheet in sheets.items():
        if not tab_name.startswith("Set - "):
            continue
        set_name = tab_name.removeprefix("Set - ")

        table = _table_below_header(sheet, "Card #")
        if table is None:
            continue
        # The checklist ends at the TOTAL row.
        card_ids = table["Card #"].astype(str).str.strip()
        end = card_ids.eq("TOTAL").idxmax() if card_ids.eq("TOTAL").any() else table.index[-1] + 1
        table = table.loc[: end - 1]
        table = table[table["Card #"].notna()]

        in_hand_column = next(c for c in table.columns if c.startswith("In hand"))
        checklist = pd.DataFrame({
            "set_name": set_name,
            "card_number": table["Card #"].astype(str).str.strip(),
            "name": table["Name"].astype(str).str.strip(),
            "copies": pd.to_numeric(table[in_hand_column], errors="coerce").fillna(0).astype(int),
        })

        # A separate personal checklist tab, like "Mega Heads"?
        if set_name in sheets:
            personal = _table_below_header(sheets[set_name], "Card No.")
            if personal is not None and "Owned?" in personal.columns:
                personal = personal[personal["Card No."].notna()]
                personal_qty = dict(zip(
                    personal["Card No."].astype(str).str.strip(),
                    pd.to_numeric(personal["Qty"], errors="coerce").fillna(0).astype(int),
                ))
                personal_owned = dict(zip(
                    personal["Card No."].astype(str).str.strip(),
                    personal["Owned?"].astype(str).str.strip().str.lower().eq("yes"),
                ))
                # Use whichever tab shows more copies.
                checklist["copies"] = [
                    max(c, personal_qty.get(n, 0) if personal_owned.get(n, False) else 0)
                    for c, n in zip(checklist["copies"], checklist["card_number"])
                ]

        checklist["owned"] = checklist["copies"] > 0
        rows.append(checklist)

    if not rows:
        return pd.DataFrame(columns=["set_name", "card_number", "name", "copies", "owned"])
    return pd.concat(rows, ignore_index=True)


if __name__ == "__main__":
    # This part only runs when you type: python data_loader.py
    cards, purchases = load_inventory()

    print(f"Single cards (rows): {len(cards)}")
    print(f"Total card copies:   {cards['quantity'].sum()}")
    print(f"Characters:          {cards['character'].nunique()}")
    print(f"Box / lot purchases: {len(purchases)}")

    print("\nCards by set:")
    print(cards.groupby("set_name")["quantity"].sum().sort_values(ascending=False).to_string())

    print("\nCards by rarity:")
    print(cards.groupby("rarity", observed=False)["quantity"].sum().to_string())

    print("\nColumns the app can see:", ", ".join(cards.columns))
