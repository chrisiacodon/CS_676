"""
ebay_prices.py - looks up approximate values for your cards on eBay.

For each kind of card you own, it searches eBay's current "Buy It Now"
listings and saves the median (middle) asking price to prices.csv.

Asking prices are what sellers WANT, not what cards sold for, so they are
usually a bit higher than real sale prices. The app labels them as
"approximate asking price".

Privacy: only card names (like "VeeFriends 2026 Topps Chrome Gary Bee
Green Refractor /99") are sent to eBay. Nothing else from your spreadsheet.

How to run it (virtual environment turned on):
    python ebay_prices.py --preview   # show the search phrases, no eBay calls
    python ebay_prices.py             # look up cards not yet in prices.csv
    python ebay_prices.py --refresh   # look up every card again
"""

import os
import re
import statistics
import sys
import time
from datetime import date

import pandas as pd
import requests
from dotenv import load_dotenv

from data_loader import PROJECT_FOLDER, load_inventory

PRICES_FILE = PROJECT_FOLDER / "prices.csv"
# Every price ever looked up, one row per card per check, so price jumps can be spotted.
HISTORY_FILE = PROJECT_FOLDER / "price_history.csv"
# Prices for the made-up sample collection (made by make_sample_data.py).
# Shared on GitHub, so the sample shows values for people without eBay keys.
SAMPLE_PRICES_FILE = PROJECT_FOLDER / "sample_prices.csv"
HISTORY_COLUMNS = ["looked_up", "price_key", "asking_price", "confidence"]

# eBay web addresses for logging in and for searching listings.
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"

# The columns that make two cards "the same kind of card" for pricing.
PRICE_KEY_COLUMNS = ["set_name", "character", "card_type", "parallel", "print_run", "grade"]


# ---------------------------------------------------------------------------
# 1. Turning a card into an eBay search phrase
# ---------------------------------------------------------------------------

# Words in your descriptions that sellers usually don't put in titles.
# Leaving them in would make eBay find fewer (or no) listings.
FILLER_WORDS = [
    "short print", "parallel", "variant", "variation", "insert", "base",
    "numbered", "assumed", "autographed", "vf",
]

# A few descriptions are easier to handle by hand.
SPECIAL_DESCRIPTIONS = {
    # The print run (/30) is added separately, so nothing else is needed.
    "Numbered /30, base-card look": "",
}


def search_words_for_parallel(parallel):
    """Clean one parallel description into the words a seller would use.

    "Gold Refractor (looks brown)"        -> "Gold Refractor"
    "Chalkboard, Red parallel"            -> "Chalkboard Red"
    "Sapphire parallel"                   -> "Sapphire"
    """
    text = str(parallel) if pd.notna(parallel) else ""
    text = re.sub(r"\(.*?\)", "", text).strip()   # remove notes in (parentheses)
    for start, replacement in SPECIAL_DESCRIPTIONS.items():
        if text.startswith(start):
            return replacement
    text = text.replace(",", " ")
    for word in FILLER_WORDS:
        text = re.sub(rf"\b{word}\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"/\s*\d+", " ", text)            # the print run is added separately
    return " ".join(text.split())                    # tidy up extra spaces


def skip_reason(card):
    """Some cards are one of a kind, so no other listing is a fair comparison.
    Returns the reason to skip, or None if the card can be looked up."""
    description = str(card["parallel"]).lower()
    if "1/1" in description and "artist" in description:
        return "One-of-a-kind sketch card"
    if "signed in person" in description:
        return "Signed in person (not a factory autograph)"
    return None


def clean_character(character):
    """Remove notes and quote marks from a character name for searching.
    'Cody "Clix" Conrod' -> 'Cody Clix Conrod'; 'Grateful Goldfish (unconfirmed)' -> 'Grateful Goldfish'
    """
    text = re.sub(r"\(.*?\)", "", str(character))
    return " ".join(text.replace('"', "").split())


def search_phrase(card, short=False):
    """Build the full eBay search phrase for one kind of card.

    short=True makes a shorter backup phrase, used when the full one finds
    nothing: no year, and only the last two words of the character's name
    (sellers often shorten long names).
    """
    character = clean_character(card["character"])
    if short:
        parts = ["VeeFriends Topps Chrome", " ".join(character.split()[-2:])]
    else:
        parts = ["VeeFriends", card["set_name"], character]
    parts.append(search_words_for_parallel(card["parallel"]))
    if card["card_type"] == "Autograph":
        parts.append("Auto")
    if pd.notna(card["print_run"]) and card["print_run"] > 1:
        parts.append(f"/{int(card['print_run'])}")
    if card["grade"] != "Raw":
        parts.append(card["grade"])                 # like "PSA 10"
    return " ".join(p for p in parts if p)


# ---------------------------------------------------------------------------
# 2. Keeping only the listings that really match the card
# ---------------------------------------------------------------------------

# Listings with these words sell several cards or a mystery card, so their
# price doesn't belong to one card.
NOT_A_SINGLE_CARD = re.compile(
    r"\b(lot|lots|pick|choose|bundle|complete set|set of|box|pack|packs|break|case)\b",
    re.IGNORECASE,
)
GRADED = re.compile(r"\b(PSA|CGC|BGS|SGC|TAG)\b", re.IGNORECASE)
ANY_SERIAL = re.compile(r"/\s*\d{1,4}\b")

# Words that name a special version of a card. For an UNNUMBERED card, a
# listing that uses one of these words (and our search phrase doesn't) is a
# different version, like a Yellow Refractor when you own the base card.
# Numbered cards don't need this: the "/99" check already pins them down.
VARIANT_WORDS = [
    "refractor", "x-fractor", "xfractor", "sapphire", "sketch", "auto", "autograph",
    "sticker", "insert", "manga", "chalkboard", "neon", "mega", "condors", "balance",
    "pearl", "raywave", "wave", "rainbow", "invisible", "haze", "flame", "erupt",
    "1986", "iconics", "y2k", "mini-diamond", "gold", "green", "blue", "purple",
    "pink", "orange", "red", "black", "yellow", "aqua", "white", "eye", "eyes",
    "sp", "ssp", "short print", "variation", "variant", "case hit",
]


def names_other_version(title, phrase):
    """True if the title names a version word that isn't in our search phrase."""
    title, phrase = title.lower(), phrase.lower()
    for word in VARIANT_WORDS:
        pattern = rf"(?<![\w-]){re.escape(word)}(?![\w-])"   # whole word only
        if re.search(pattern, title) and not re.search(pattern, phrase):
            return True
    return False


def listing_matches(title, card):
    """True if an eBay listing title looks like the same kind of card."""
    if NOT_A_SINGLE_CARD.search(title):
        return False

    # The character's last word (like "Bee" or "Walrus") must be in the title.
    # Punctuation is ignored, so "Dirt!" also matches "Dirt".
    last_word = re.sub(r"[^\w-]", "", clean_character(card["character"]).split()[-1])
    if last_word.lower() not in title.lower():
        return False

    # Graded card: the title must show the same grade. Raw card: no slabs.
    if card["grade"] != "Raw":
        if card["grade"].lower() not in title.lower():
            return False
    elif GRADED.search(title):
        return False

    # Numbered card: the title must show the same print run, like "/99".
    # Unnumbered card: skip numbered listings (they're a different parallel).
    if pd.notna(card["print_run"]) and card["print_run"] > 1:
        if not re.search(rf"/\s*0*{int(card['print_run'])}\b", title):
            return False
    else:
        if ANY_SERIAL.search(title):
            return False
        if names_other_version(title, search_phrase(card)):
            return False

    return True


# ---------------------------------------------------------------------------
# 3. Talking to eBay
# ---------------------------------------------------------------------------

def get_ebay_token():
    """Swap your eBay keys (from .env) for a token that lasts 2 hours."""
    load_dotenv(PROJECT_FOLDER / ".env")
    client_id = os.environ.get("EBAY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        sys.exit("The eBay keys are missing from .env (EBAY_CLIENT_ID / EBAY_CLIENT_SECRET).")

    response = requests.post(
        TOKEN_URL,
        auth=(client_id, client_secret),
        data={"grant_type": "client_credentials",
              "scope": "https://api.ebay.com/oauth/api_scope"},
        timeout=30,
    )
    if response.status_code != 200:
        sys.exit(
            f"eBay did not accept the keys ({response.status_code}: "
            f"{response.json().get('error_description', 'no details')}). "
            "On developer.ebay.com, check the keyset isn't marked 'non compliant'."
        )
    return response.json()["access_token"]


def search_ebay(token, phrase):
    """Return the Buy It Now listings eBay finds for a search phrase (up to 50)."""
    response = requests.get(
        SEARCH_URL,
        headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_US"},
        params={"q": phrase, "limit": 50,
                "filter": "buyingOptions:{FIXED_PRICE},priceCurrency:USD"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("itemSummaries", [])


def estimate_price(prices):
    """Turn the matching asking prices into one estimate.

    3 or more listings: the median (middle) price, which one very high or
    very low listing can't pull off course.
    1 or 2 listings: the lowest price. With so few, the median is just an
    average and one silly price ruins it; asking prices already run high,
    so the lowest is the safer guess.
    """
    if not prices:
        return None
    if len(prices) >= 3:
        return round(statistics.median(prices), 2)
    return round(min(prices), 2)


def confidence(listings_used):
    """How much to trust a price, based on how many listings it came from."""
    if listings_used >= 5:
        return "high"
    if listings_used >= 3:
        return "medium"
    if listings_used >= 1:
        return "low"
    return ""


def price_one_card(token, card, already_searched):
    """Search eBay for one kind of card and summarize the matching prices.

    `already_searched` remembers eBay's answer for each phrase during this run,
    so the same phrase is never sent to eBay twice.
    """
    def matching_prices(phrase):
        if phrase not in already_searched:
            already_searched[phrase] = search_ebay(token, phrase)
            time.sleep(0.2)   # be polite: don't flood eBay with requests
        listings = already_searched[phrase]
        matches = [
            item for item in listings
            if "price" in item and listing_matches(item.get("title", ""), card)
        ]
        return listings, matches

    phrase = search_phrase(card)
    listings, matches = matching_prices(phrase)
    if not matches:
        # Nothing matched: try the shorter backup phrase.
        phrase = search_phrase(card, short=True)
        listings, matches = matching_prices(phrase)
    prices = [float(item["price"]["value"]) for item in matches]

    return {
        "search_phrase": phrase,
        "listings_found": len(listings),
        "listings_used": len(prices),
        "asking_price": estimate_price(prices),
        "confidence": confidence(len(prices)),
        "lowest": min(prices) if prices else None,
        "highest": max(prices) if prices else None,
        "note": "" if prices else "No matching listings",
        "image_url": pick_image(matches),
    }


def pick_image(matches):
    """A public eBay photo of this card, to show in the app.

    Uses the matching listing whose price is closest to the middle price,
    since an oddly cheap or expensive listing is more likely the wrong card.
    """
    with_pictures = [item for item in matches if item.get("image", {}).get("imageUrl")]
    if not with_pictures:
        return ""
    middle = estimate_price([float(item["price"]["value"]) for item in with_pictures])
    best = min(with_pictures, key=lambda item: abs(float(item["price"]["value"]) - middle))
    return best["image"]["imageUrl"]


# ---------------------------------------------------------------------------
# 4. Putting it together
# ---------------------------------------------------------------------------

def add_prices(cards):
    """Add the saved eBay prices to the cards table. New columns:

    asking_price - approximate asking price for one copy (blank if none)
    confidence   - high / medium / low, from how many listings it came from
    value        - asking_price x quantity
    price_note   - why there's no price, like "No matching listings"
    short_name   - a short card label for charts, like "Woke Walrus - Green Refractor /99"

    If prices.csv doesn't exist yet, the columns are added but left blank.
    """
    cards = cards.copy()
    cards["price_key"] = cards.apply(price_key, axis=1)
    # Your own prices.csv wins; sample_prices.csv fills in when there's no file of your own.
    files = [f for f in (SAMPLE_PRICES_FILE, PRICES_FILE) if f.exists()]
    if files:
        prices = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
        if "image_url" not in prices.columns:   # older files saved before pictures
            prices["image_url"] = ""
        prices = prices[["price_key", "asking_price", "confidence", "note", "image_url"]]
        prices = prices.drop_duplicates("price_key", keep="last")
    else:
        prices = pd.DataFrame(columns=["price_key", "asking_price", "confidence", "note", "image_url"])
    cards = cards.merge(prices, on="price_key", how="left").rename(columns={"note": "price_note"})
    cards["asking_price"] = pd.to_numeric(cards["asking_price"], errors="coerce")
    cards["confidence"] = cards["confidence"].fillna("")
    cards["price_note"] = cards["price_note"].fillna("")
    cards["image_url"] = cards["image_url"].fillna("")
    cards["value"] = cards["asking_price"] * cards["quantity"]

    def short_name(card):
        words = search_words_for_parallel(card["parallel"])
        run = f" /{int(card['print_run'])}" if pd.notna(card["print_run"]) and card["print_run"] > 1 else ""
        grade = f" {card['grade']}" if card["grade"] != "Raw" else ""
        return f"{clean_character(card['character'])} - {words or 'Base'}{run}{grade}"

    cards["short_name"] = cards.apply(short_name, axis=1)
    return cards


def kinds_of_cards(cards):
    """One row per kind of card (copies of the same card are priced once)."""
    return cards.drop_duplicates(PRICE_KEY_COLUMNS)[PRICE_KEY_COLUMNS].reset_index(drop=True)


def _key_part(value):
    """Write one value the same way every time: blank if missing, 99 not 99.0."""
    if pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def price_key(card):
    """A text label that identifies a kind of card, used to match prices to cards.
    Example: "2026 Topps Chrome | Woke Walrus | Parallel / Refractor | Green Refractor | 99 | Raw"
    """
    return " | ".join(_key_part(card[c]) for c in PRICE_KEY_COLUMNS)


def save_history(rows):
    """Add rows of prices to price_history.csv (the file is created the first time)."""
    rows = pd.DataFrame(rows).reindex(columns=HISTORY_COLUMNS)
    rows = rows[rows["asking_price"].notna()]
    rows.to_csv(HISTORY_FILE, mode="a", header=not HISTORY_FILE.exists(), index=False)


def update_prices(refresh=False, progress=None, cards=None):
    """Look up eBay asking prices and save them in prices.csv.

    refresh=False only looks up cards that don't have a price yet.
    refresh=True looks up every card again (this is the daily check).
    progress, if given, is called with (number done, total) after each card.
    cards, if given, are the cards to look up (e.g. an imported collection);
    otherwise the inventory spreadsheet in the project folder is used.
    Prices of other cards already in prices.csv are kept.
    """
    if cards is None:
        cards, _ = load_inventory()
    kinds = kinds_of_cards(cards)

    # The very first time, start the history with the prices we already have.
    if PRICES_FILE.exists() and not HISTORY_FILE.exists():
        save_history(pd.read_csv(PRICES_FILE))

    old = pd.read_csv(PRICES_FILE) if PRICES_FILE.exists() else pd.DataFrame()
    already_done = set(old["price_key"]) if not old.empty and not refresh else set()
    to_do = sum(price_key(card) not in already_done for _, card in kinds.iterrows())

    token = get_ebay_token()
    already_searched = {}
    new_rows = []
    for _, card in kinds.iterrows():
        key = price_key(card)
        if key in already_done:
            continue
        row = {"price_key": key, "looked_up": date.today().isoformat()}
        reason = skip_reason(card)
        if reason:
            row.update(search_phrase=search_phrase(card), note=reason)
        else:
            try:
                row.update(price_one_card(token, card, already_searched))
            except requests.RequestException as error:
                row.update(search_phrase=search_phrase(card), note=f"eBay error: {error}")
        new_rows.append(row)
        price = f"${row['asking_price']:.2f}" if row.get("asking_price") else row["note"]
        print(f"{len(new_rows):>3}. {row['search_phrase'][:80]:<80} {price}")
        if progress:
            progress(len(new_rows), to_do)

    # Replace the old rows for the cards just looked up; keep all the others.
    if new_rows and not old.empty:
        old = old[~old["price_key"].isin({row["price_key"] for row in new_rows})]
    combined = pd.concat([old, pd.DataFrame(new_rows)], ignore_index=True)
    combined.to_csv(PRICES_FILE, index=False)
    save_history(new_rows)
    priced = combined["asking_price"].notna().sum()
    print(f"\nSaved {PRICES_FILE.name}: {priced} of {len(combined)} kinds of card have a price.")


def preview():
    """Print the search phrases without contacting eBay."""
    cards, _ = load_inventory()
    kinds = kinds_of_cards(cards)
    skipped = 0
    for _, card in kinds.iterrows():
        reason = skip_reason(card)
        skipped += bool(reason)
        print(f"{search_phrase(card):<85} {'SKIP: ' + reason if reason else ''}")
    phrases = {search_phrase(card) for _, card in kinds.iterrows() if not skip_reason(card)}
    print(f"\n{len(kinds)} kinds of card, {skipped} skipped as one of a kind, "
          f"{len(phrases)} different eBay searches.")


if __name__ == "__main__":
    if "--preview" in sys.argv:
        preview()
    else:
        update_prices(refresh="--refresh" in sys.argv)
