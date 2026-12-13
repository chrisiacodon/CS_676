"""
alerts.py - find cards that may be worth selling.

A card gets a sell alert when its eBay asking price is at or above the
threshold (default $100). Alerts are marked as:
  - "New"       the price crossed the threshold since the last check
  - "Up 25%"    already above the threshold, and the price went up a lot
  - "Above"     already above the threshold last time too

The daily check looks up every card's eBay price again, then lists the alerts.
Run it from the terminal (it takes about 3 minutes):
    python alerts.py
It also runs every day at 9 AM by itself: see daily_check.plist.
"""

import subprocess
import sys
from urllib.parse import quote_plus

import pandas as pd

from data_loader import load_inventory
from ebay_prices import HISTORY_FILE, PRICES_FILE, add_prices, update_prices

SELL_THRESHOLD = 100   # dollars
BIG_JUMP = 0.20        # a 20% rise counts as a big jump


def last_check_date():
    """The date of the most recent eBay price check, or None."""
    if not PRICES_FILE.exists():
        return None
    return pd.to_datetime(pd.read_csv(PRICES_FILE)["looked_up"]).max().date()


def previous_prices():
    """For each card, the asking price from the check before the latest one."""
    if not HISTORY_FILE.exists():
        return pd.Series(dtype=float)
    history = pd.read_csv(HISTORY_FILE).sort_values("looked_up")
    latest_date = history.groupby("price_key")["looked_up"].transform("max")
    earlier = history[history["looked_up"] < latest_date]
    return earlier.groupby("price_key")["asking_price"].last()


def ebay_links(phrase):
    """Links to the same eBay search: cards for sale now, and cards that sold."""
    search = "https://www.ebay.com/sch/i.html?_nkw=" + quote_plus(phrase)
    return search + "&LH_BIN=1", search + "&LH_Sold=1&LH_Complete=1"


def sell_alerts(cards, threshold=SELL_THRESHOLD, include_keepers=False):
    """One row per kind of card you own whose asking price is at or above the threshold."""
    if "asking_price" not in cards:
        cards = add_prices(cards)
    owned = cards[cards["asking_price"] >= threshold]
    if not include_keepers:
        owned = owned[owned["plan"] != "Keep (PC)"]
    if owned.empty:
        return pd.DataFrame()

    alerts = owned.groupby("price_key").agg(
        card=("short_name", "first"),
        set_name=("set_name", "first"),
        copies=("quantity", "sum"),
        price=("asking_price", "first"),
        confidence=("confidence", "first"),
        plan=("plan", lambda plans: ", ".join(sorted(set(plans.dropna()))) or "—"),
    ).reset_index()

    alerts["previous"] = alerts["price_key"].map(previous_prices())
    change = alerts["price"] / alerts["previous"] - 1

    def status(row, change):
        if pd.isna(row["previous"]):
            return "First check"
        if row["previous"] < threshold:
            return "New"
        if change >= BIG_JUMP:
            return f"Up {change:.0%}"
        return "Above"

    alerts["status"] = [status(row, c) for (_, row), c in zip(alerts.iterrows(), change)]

    # eBay search links, so you can check listings and recent sales yourself.
    if PRICES_FILE.exists():
        phrases = pd.read_csv(PRICES_FILE).set_index("price_key")["search_phrase"]
        links = alerts["price_key"].map(phrases).fillna(alerts["card"]).map(ebay_links)
        alerts["for_sale_link"] = [l[0] for l in links]
        alerts["sold_link"] = [l[1] for l in links]

    # New and jumped alerts first, then the most valuable.
    order = alerts["status"].map(lambda s: 0 if s == "New" else 1 if s.startswith("Up") else 2)
    return alerts.assign(order=order).sort_values(["order", "price"], ascending=[True, False]).drop(columns="order")


def notify_mac(title, message):
    """Show a notification in the corner of the Mac screen."""
    script = f'display notification "{message}" with title "{title}"'
    subprocess.run(["osascript", "-e", script], check=False)


def daily_check(progress=None, cards=None):
    """Look up every card's price again, then return the sell alerts.

    cards: the cards to check; by default the inventory spreadsheet.
    """
    if cards is None:
        cards, _ = load_inventory()
    update_prices(refresh=True, progress=progress, cards=cards)
    return sell_alerts(cards)


if __name__ == "__main__":
    from datetime import datetime
    print(f"=== Sell alert check, {datetime.now():%Y-%m-%d %H:%M} ===")
    alerts = daily_check() if "--no-refresh" not in sys.argv else sell_alerts(load_inventory()[0])
    if alerts.empty:
        print(f"\nNo cards at ${SELL_THRESHOLD}+ right now.")
        sys.exit()
    print(f"\n{len(alerts)} cards with an asking price of ${SELL_THRESHOLD} or more:")
    for _, a in alerts.iterrows():
        print(f"  [{a['status']:>11}] {a['card'][:60]:<60} ${a['price']:>8,.2f}  x{a['copies']}")
    news = alerts[alerts["status"].isin(["New"]) | alerts["status"].str.startswith("Up")]
    if len(news):
        notify_mac("VeeFriends sell alert",
                   f"{len(news)} card(s) newly worth ${SELL_THRESHOLD}+ on eBay. Open the app to see them.")
