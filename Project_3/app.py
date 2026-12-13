"""
app.py - the Streamlit web app for the VeeFriends card inventory.

Start it from the terminal (with the virtual environment turned on):
    streamlit run app.py

Layout: the sidebar has the page menu ("deep dives") and the filters.
The Overview page shows the headline numbers and one summary chart.
The colors (black background) are set in .streamlit/config.toml.
"""

import io
from pathlib import Path

import pandas as pd
import streamlit as st

import ai_questions
import alerts
import charts
import template
from data_loader import RARITY_ORDER, find_latest_file, load_inventory, load_set_checklists
from ebay_prices import add_prices

st.set_page_config(page_title="VeeFriends Card Inventory", page_icon="🃏", layout="wide")

# A little extra styling on top of the dark theme: a big headline number,
# and stat tiles with a subtle card background.
st.markdown("""
<style>
.hero-label { color: #9c9c9c; font-size: 0.95rem; margin-bottom: -0.4rem; }
.hero-value { color: #efefef; font-size: 3.4rem; font-weight: 650; line-height: 1.15; }
.hero-note  { color: #9c9c9c; font-size: 0.85rem; }
[data-testid="stMetric"] {
    background: #191919; border: 1px solid rgba(255,255,255,0.10);
    border-radius: 10px; padding: 0.8rem 1rem;
}
</style>
""", unsafe_allow_html=True)


@st.cache_data
def get_data(file_bytes):
    """Load and clean the spreadsheet.

    @st.cache_data makes Streamlit remember the result, so the spreadsheet
    is only re-read when a different file is used, not on every click.
    """
    cards, purchases = load_inventory(io.BytesIO(file_bytes))
    checklists = load_set_checklists(io.BytesIO(file_bytes))
    return cards, purchases, checklists


@st.cache_data
def get_template_data(file_bytes=None, text=None, filename=""):
    """Load a filled-in template, a .csv, or pasted text (see template.py)."""
    return template.load_template(file_bytes, text, filename)


@st.cache_data
def template_bytes():
    return template.build_template()


# ---------------------------------------------------------------------------
# 1. Sidebar: the page menu.
# ---------------------------------------------------------------------------
PAGES = {
    "Overview": "🏠",
    "Value": "💰",
    "Rarity & card types": "💎",
    "Characters & timeline": "🐾",
    "Set completeness": "✅",
    "All cards": "📋",
    "Duplicates": "👯",
    "Sell alerts": "🔔",
    "Ask AI": "💬",
}
st.sidebar.title("🃏 VeeFriends")
st.sidebar.caption("2025 & 2026 Topps Chrome")
page = st.sidebar.radio(
    "Deep dives", list(PAGES), format_func=lambda name: f"{PAGES[name]}  {name}",
)

# ---------------------------------------------------------------------------
# 2. Load the spreadsheet: an uploaded one, or the newest in the project folder.
# ---------------------------------------------------------------------------
with st.sidebar.expander("Import a spreadsheet"):
    st.markdown("**Want to see your own collection?** Download the template, fill it in "
                "yourself or let an AI do it, then upload it here.")
    st.download_button("⬇️ Download the template", template_bytes(),
                       file_name="VeeFriends_Collection_Template.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       width="stretch")
    with st.popover("🤖 Get the AI prompt", width="stretch"):
        st.markdown("Copy this (button at the top right of the box) into an AI chat such as "
                    "Claude, then list your cards or add photos of them at the end.")
        st.code(template.AI_PROMPT, language=None, wrap_lines=True)
    uploaded = st.file_uploader("Upload the filled-in template, a .csv, or an inventory file",
                                type=["xlsx", "csv"])
    pasted = st.text_area("…or paste the AI's table here", height=110,
                          placeholder="Set,Character,Card #,Card Type,…")

SAMPLE_FILE = Path(__file__).parent / "sample_collection.csv"   # made by make_sample_data.py
imported = False      # True when showing someone's template / pasted collection
problems = []
try:
    if pasted.strip():
        cards, problems = get_template_data(text=pasted)
        checklists = pd.DataFrame(columns=["set_name", "card_number", "name", "copies", "owned"])
        source_name, imported = "the pasted table", True
    elif uploaded is not None and (uploaded.name.lower().endswith(".csv")
                                   or template.is_template(uploaded.getvalue())):
        cards, problems = get_template_data(uploaded.getvalue(), filename=uploaded.name)
        checklists = pd.DataFrame(columns=["set_name", "card_number", "name", "copies", "owned"])
        source_name, imported = f"uploaded file {uploaded.name}", True
    else:
        if uploaded is not None:
            file_bytes = uploaded.getvalue()
            source_name = f"uploaded file {uploaded.name}"
        elif (latest := find_latest_file()) is not None:
            # The newest VeeFriends_Inventory*.xlsx saved in the project folder.
            file_bytes = latest.read_bytes()
            source_name = latest.name
        elif SAMPLE_FILE.exists():
            # No real spreadsheet (e.g. downloaded from GitHub): show the made-up sample.
            file_bytes, source_name = None, "made-up sample collection"
        else:
            st.info("Download the template from **Import a spreadsheet** in the sidebar, "
                    "fill it in, and upload it to see your collection.")
            st.stop()
        if file_bytes is None:
            cards, problems = get_template_data(SAMPLE_FILE.read_bytes(), filename=SAMPLE_FILE.name)
            checklists = pd.DataFrame(columns=["set_name", "card_number", "name", "copies", "owned"])
            imported = True
            st.info("👋 You're looking at a **made-up sample collection**. To see your own, open "
                    "**Import a spreadsheet** in the sidebar and download the template.")
        else:
            cards, purchases, checklists = get_data(file_bytes)
except (ValueError, KeyError, pd.errors.ParserError) as error:
    # ValueError / ParserError: not a readable table, or a required column is missing.
    # KeyError: an inventory file is missing a column the app needs.
    st.error(
        "The app couldn't read that. Use the template from **Import a spreadsheet** "
        f"(or its exact column headings). Details: {error}"
    )
    st.stop()

if problems:
    with st.sidebar.expander(f"⚠️ {len(problems)} row(s) skipped"):
        st.write("\n".join(f"- {p}" for p in problems))
if cards.empty:
    st.warning("No cards found. Check that each row has a Set (2025 or 2026 Topps Chrome) "
               "and a Character.")
    st.stop()

# Add the eBay asking prices from prices.csv (made by ebay_prices.py).
# This runs on every refresh, so new prices show up right away.
cards = add_prices(cards)
has_prices = cards["asking_price"].notna().any()
never_checked = (cards["asking_price"].isna() & cards["price_note"].eq("")).sum()
if imported and never_checked:
    st.sidebar.info(f"{never_checked} card(s) haven't been looked up on eBay yet. "
                    "Go to 🔔 Sell alerts and click **Check eBay now**.")

# ---------------------------------------------------------------------------
# 3. Sidebar filters. An empty filter means "show everything".
# ---------------------------------------------------------------------------
FILTERED_PAGES = ["Overview", "Value", "Rarity & card types", "Characters & timeline",
                  "All cards", "Duplicates"]
st.sidebar.header("Filters")
if page not in FILTERED_PAGES:
    st.sidebar.caption(f"Filters don't apply to {page}.")
chosen_sets = st.sidebar.multiselect("Set", sorted(cards["set_name"].unique()))
rarities_owned = [r for r in RARITY_ORDER if r in set(cards["rarity"])]
chosen_rarities = st.sidebar.multiselect("Rarity", rarities_owned)
chosen_types = st.sidebar.multiselect("Card type", sorted(cards["card_type"].unique()))
chosen_grades = st.sidebar.multiselect("Grade", sorted(cards["grade"].unique()))
search = st.sidebar.text_input("Search character or parallel", placeholder="e.g. Gary Bee")
st.sidebar.caption(f"Data: {source_name}")

shown = cards
if chosen_sets:
    shown = shown[shown["set_name"].isin(chosen_sets)]
if chosen_rarities:
    shown = shown[shown["rarity"].isin(chosen_rarities)]
if chosen_types:
    shown = shown[shown["card_type"].isin(chosen_types)]
if chosen_grades:
    shown = shown[shown["grade"].isin(chosen_grades)]
if search:
    in_character = shown["character"].str.contains(search, case=False, na=False)
    in_parallel = shown["parallel"].str.contains(search, case=False, na=False)
    shown = shown[in_character | in_parallel]
is_filtered = len(shown) != len(cards)

PRICE_NOTE = ("Approximate: based on current eBay Buy It Now asking prices, which are "
              "usually higher than what cards actually sell for.")


def show_chart(fig):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def no_cards_message():
    st.info("No cards match these filters. Clear some filters in the sidebar.")


# ---------------------------------------------------------------------------
# 4. The pages.
# ---------------------------------------------------------------------------
def overview_page():
    st.title("My VeeFriends collection")
    if shown.empty:
        no_cards_message()
        return

    # The headline: estimated value, big.
    if has_prices:
        priced = int(shown.loc[shown["asking_price"].notna(), "quantity"].sum())
        total = int(shown["quantity"].sum())
        st.markdown(
            f'<div class="hero-label">Estimated value{" (filtered)" if is_filtered else ""}</div>'
            f'<div class="hero-value">${shown["value"].sum():,.0f}</div>'
            f'<div class="hero-note">{priced} of {total} cards have an eBay price. {PRICE_NOTE}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.info("No eBay values yet. Go to 🔔 Sell alerts and click **Check eBay now**.")
    st.write("")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Cards", int(shown["quantity"].sum()))
    col2.metric("Characters", shown["character"].nunique())
    col3.metric("Numbered cards", int(shown.loc[shown["print_run"].notna(), "quantity"].sum()))
    col4.metric("1/1s", int(shown.loc[shown["rarity"] == "1/1", "quantity"].sum()))

    if has_prices and shown["value"].sum() > 0:
        st.subheader("Where the value comes from")
        st.caption("Estimated value split by rarity, rarest on the left. Hover a piece for details. "
                   "Cards without an eBay price (like most 1/1 sketches) count as $0 here.")
        show_chart(charts.value_summary(shown))

    # A nudge toward the sell alerts page.
    sell = alerts.sell_alerts(cards)
    if not sell.empty:
        new = int((sell["status"] == "New").sum())
        st.info(f"🔔 {len(sell)} cards have an eBay asking price of ${alerts.SELL_THRESHOLD}+"
                + (f", including {new} new since the last check" if new else "")
                + ". See **Sell alerts** in the sidebar.")


def value_page():
    st.title("💰 Value")
    st.caption(PRICE_NOTE)
    if shown.empty:
        no_cards_message()
        return
    if not (has_prices and shown["asking_price"].notna().any()):
        st.info("No eBay values yet. Go to 🔔 Sell alerts and click **Check eBay now**.")
        return
    st.subheader("Most valuable cards")
    st.caption("Asking price for one copy. Hover a bar to see how confident the price is.")
    show_chart(charts.most_valuable(shown))
    left, right = st.columns(2)
    with left:
        st.subheader("Value by set")
        show_chart(charts.value_by(shown, "set_name"))
    with right:
        st.subheader("Value by rarity")
        st.caption("Rarest first.")
        show_chart(charts.value_by(shown, "rarity", order=RARITY_ORDER))


def rarity_page():
    st.title("💎 Rarity & card types")
    if shown.empty:
        no_cards_message()
        return
    st.subheader("Collection by set")
    show_chart(charts.set_split(shown))
    left, right = st.columns(2)
    with left:
        st.subheader("Cards by rarity")
        st.caption("Rarest first. Rarity comes from the print run (how many copies exist).")
        show_chart(charts.by_rarity(shown))
    with right:
        st.subheader("Cards by type")
        st.caption("Most common first.")
        show_chart(charts.by_card_type(shown))


def characters_page():
    st.title("🐾 Characters & timeline")
    if shown.empty:
        no_cards_message()
        return
    st.subheader("Top 15 characters")
    st.caption("The characters you own the most cards of.")
    show_chart(charts.top_characters(shown))
    st.subheader("Cards added each week")
    timeline, undated = charts.added_over_time(shown)
    st.caption(f"Based on purchase date. {undated} cards have no date and aren't shown.")
    show_chart(timeline)


def sets_page():
    st.title("✅ Set completeness")
    st.caption(
        "2026 Topps Chrome insert sets, from the \"Set - …\" checklist tabs in your "
        "spreadsheet. A card counts as owned if you have at least one copy."
    )
    if checklists.empty:
        st.info("No \"Set - …\" checklist tabs were found in the spreadsheet.")
        return
    complete = checklists.groupby("set_name")["owned"].all()
    st.metric("Complete sets", f"{int(complete.sum())} of {len(complete)}")

    st.subheader("How complete is each set?")
    show_chart(charts.set_completeness(checklists))

    missing = checklists[~checklists["owned"]]
    if missing.empty:
        st.success("You own at least one copy of every card in these sets.")
    else:
        st.subheader("Cards still missing")
        st.dataframe(
            missing[["set_name", "card_number", "name"]].rename(
                columns={"set_name": "Set", "card_number": "Card #", "name": "Name"}
            ),
            hide_index=True, width="stretch",
        )

    st.subheader("Copies of each card")
    st.caption("Copies beyond 1 are extras you could trade or sell.")
    which_set = st.selectbox("Set", checklists["set_name"].unique())
    show_chart(charts.copies_per_card(checklists[checklists["set_name"] == which_set]))


# Which columns to show in the card table, in order, with friendly headings.
TABLE_COLUMNS = {
    "image_url": "Picture",
    "id": "ID",
    "character": "Character",
    "set_name": "Set",
    "card_number": "Card #",
    "parallel": "Parallel",
    "serial": "Serial",
    "rarity": "Rarity",
    "grade": "Grade",
    "quantity": "Qty",
    "asking_price": "Value (each)",
    "confidence": "Price confidence",
    "plan": "Plan",
    "purchase_date": "Date added",
}
TABLE_FORMAT = {
    "Picture": st.column_config.ImageColumn(
        help="A public eBay photo of this card (not your copy). Click a row's picture to enlarge."
    ),
    "Date added": st.column_config.DateColumn(format="MMM D, YYYY"),
    "Value (each)": st.column_config.NumberColumn(
        format="$%.2f", help="Approximate eBay asking price for one copy"
    ),
    "Price confidence": st.column_config.TextColumn(
        help="high = 5+ matching eBay listings, medium = 3-4, low = 1-2"
    ),
}


def all_cards_page():
    st.title("📋 All cards")
    st.caption(f"Showing {len(shown)} of {len(cards)} card rows.")
    table = shown[list(TABLE_COLUMNS)].rename(columns=TABLE_COLUMNS)
    st.dataframe(table, hide_index=True, column_config=TABLE_FORMAT, width="stretch", height=600)
    st.download_button(
        "Download these cards as CSV", table.drop(columns="Picture").to_csv(index=False),
        file_name="veefriends_cards.csv", mime="text/csv",
    )
    card_viewer()


def card_viewer():
    """Pick one card and see a big picture of it next to its details."""
    st.divider()
    st.subheader("🔍 Look at a card")
    if shown.empty:
        return
    labels = shown.apply(lambda c: f"{c['short_name']} ({c['set_name']}, ID {c['id']})", axis=1)
    choice = st.selectbox("Card", labels.index, format_func=lambda i: labels[i])
    card = shown.loc[choice]

    picture, details = st.columns([1, 2])
    with picture:
        if card["image_url"]:
            st.image(card["image_url"].replace("s-l225", "s-l500"), width="stretch")
            st.caption("Public eBay listing photo, not your copy. "
                       "It may show a different copy or version.")
        else:
            st.info("No picture yet. It appears after the next eBay check.")
    with details:
        st.markdown(f"### {card['character']}")
        price = f"${card['asking_price']:,.2f}" if pd.notna(card["asking_price"]) else "No price yet"
        facts = {
            "Set": card["set_name"],
            "Card #": card["card_number"],
            "Parallel": card["parallel"],
            "Serial": card["serial"],
            "Rarity": card["rarity"],
            "Grade": card["grade"],
            "Copies you have": int(card["quantity"]),
            "Asking price (each)": price,
            "Plan": card["plan"],
        }
        for label, value in facts.items():
            if pd.notna(value) and str(value).strip():
                st.markdown(f"**{label}:** {value}".replace("$", "\\$"))


def duplicates_page():
    st.title("👯 Duplicates")
    # A duplicate is the same card (set + character + card # + parallel + grade)
    # where the total quantity is more than 1, whether it is one row with
    # Qty 2+ or several rows of the same card.
    same_card = ["set_name", "character", "card_number", "parallel", "grade"]
    dupes = (
        shown.groupby(same_card, dropna=False)
        .agg(copies=("quantity", "sum"), serials=("serial", lambda s: ", ".join(s.dropna())))
        .reset_index()
    )
    dupes = dupes[dupes["copies"] > 1].sort_values("copies", ascending=False)
    st.caption(f"{len(dupes)} cards with more than one copy.")
    st.dataframe(
        dupes.rename(columns={
            "set_name": "Set", "character": "Character", "card_number": "Card #",
            "parallel": "Parallel", "grade": "Grade", "copies": "Copies", "serials": "Serials",
        }),
        hide_index=True, width="stretch",
    )


def sell_alerts_page():
    st.title("🔔 Sell alerts")
    st.caption(
        "Cards whose eBay asking price is at or above your threshold. Asking prices are "
        "what sellers want, not what buyers pay: use the Sold link to check real sales "
        "before you list."
    )
    left, middle, right = st.columns([1, 1, 2])
    threshold = left.number_input("Alert me at ($)", min_value=10, value=alerts.SELL_THRESHOLD, step=25)
    include_keepers = middle.checkbox("Include Keep (PC) cards", value=False)

    last = alerts.last_check_date()
    with right:
        st.write(f"Last eBay check: **{last:%b %d, %Y}**" if last else "No eBay check yet.")
        if st.button("Check eBay now (about 3 minutes)"):
            bar = st.progress(0.0, text="Looking up every card on eBay…")
            alerts.daily_check(
                progress=lambda done, total: bar.progress(
                    done / max(total, 1), text=f"Looking up card {done} of {total}…"),
                cards=cards if imported else None)
            st.rerun()

    found = alerts.sell_alerts(cards, threshold, include_keepers)
    if found.empty:
        st.success(f"No cards at ${threshold}+ right now.")
        return

    new = found[found["status"] == "New"]
    jumped = found[found["status"].str.startswith("Up")]
    c1, c2, c3 = st.columns(3)
    c1.metric(f"Cards at ${threshold}+", len(found))
    c2.metric("New since last check", len(new))
    c3.metric("Big price jumps", len(jumped), help=f"Up {alerts.BIG_JUMP:.0%} or more since the last check")

    st.dataframe(
        found[["status", "card", "set_name", "copies", "price", "previous", "confidence",
               "plan", "for_sale_link", "sold_link"]],
        hide_index=True, width="stretch",
        column_config={
            "status": st.column_config.TextColumn(
                "Status", help="New = crossed the threshold since the last check. "
                "Up = already above it, and the price jumped. Above = above it last time too. "
                "First check = no earlier price to compare with yet."),
            "card": "Card", "set_name": "Set", "copies": "Copies",
            "price": st.column_config.NumberColumn("Asking price", format="$%.2f"),
            "previous": st.column_config.NumberColumn("Last check", format="$%.2f"),
            "confidence": st.column_config.TextColumn(
                "Confidence", help="high = 5+ matching eBay listings, medium = 3-4, low = 1-2"),
            "plan": "Plan",
            "for_sale_link": st.column_config.LinkColumn("For sale", display_text="Listings"),
            "sold_link": st.column_config.LinkColumn("Sold", display_text="Sold"),
        },
    )
    if (found["confidence"] == "low").any():
        st.caption("⚠️ Low confidence means only 1-2 matching listings were found, so that "
                   "price could be off. Check the listings before deciding.")


def ask_ai_page():
    st.title("💬 Ask AI")
    st.caption(
        "Ask a question about your whole collection in plain English. Claude reads "
        "your card list (no purchase costs) and answers. "
        "AI answers can be wrong, so double-check important numbers."
    )
    examples = [
        "How many cards do I have in each set?",
        "Which cards do I have duplicates of?",
        "What are my 5 most valuable cards?",
        "How many 1/1s do I own, and which characters?",
    ]
    # st.session_state keeps the conversation between clicks.
    if "chat" not in st.session_state:
        st.session_state.chat = []

    with st.form("ask_form", clear_on_submit=True):
        question = st.text_input("Your question", placeholder=examples[0])
        asked = st.form_submit_button("Ask", type="primary")
    for col, example in zip(st.columns(len(examples)), examples):
        if col.button(example, width="stretch"):
            question, asked = example, True

    if asked and question.strip():
        with st.spinner("Claude is reading your collection…"):
            try:
                answer = ai_questions.ask(question, cards, history=st.session_state.chat)
                st.session_state.chat += [
                    {"role": "user", "content": question},
                    {"role": "assistant", "content": answer},
                ]
            except Exception as error:
                st.error(ai_questions.friendly_error(error))

    # Newest question first.
    turns = st.session_state.chat
    for i in range(len(turns) - 2, -1, -2):
        st.chat_message("user").write(turns[i]["content"])
        # Escape $ so Streamlit doesn't treat "$95 ... $80" as a math formula.
        st.chat_message("assistant").write(turns[i + 1]["content"].replace("$", "\\$"))
    if turns and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()


{
    "Overview": overview_page,
    "Value": value_page,
    "Rarity & card types": rarity_page,
    "Characters & timeline": characters_page,
    "Set completeness": sets_page,
    "All cards": all_cards_page,
    "Duplicates": duplicates_page,
    "Sell alerts": sell_alerts_page,
    "Ask AI": ask_ai_page,
}[page]()
