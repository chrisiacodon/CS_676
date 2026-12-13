"""
make_sample_data.py - builds a made-up sample collection for people trying the app.

The app shows sample_collection.csv when there's no real inventory spreadsheet,
so anyone who downloads the project from GitHub sees a working app right away.

The cards are random: real VeeFriends characters and card numbers from the
2025/2026 Topps Chrome checklists, mixed with random parallels, serial numbers,
grades and quantities. It is NOT anyone's real collection, and it has no costs.

sample_prices.csv holds eBay asking prices for these sample cards, so the
sample shows values even without eBay API keys.

How to run it (needs the real inventory and eBay keys in .env):
    python make_sample_data.py
"""

import random
from datetime import date, timedelta

import pandas as pd

import ebay_prices
from data_loader import load_inventory
from template import COLUMNS, load_template

SAMPLE_FILE = ebay_prices.PROJECT_FOLDER / "sample_collection.csv"
SAMPLE_PRICES_FILE = ebay_prices.SAMPLE_PRICES_FILE

# Common parallels for each set: (name, print run or None if unnumbered).
PARALLELS = {
    "2026 Topps Chrome": [("Refractor", None), ("X-Fractor", None), ("Sapphire", None),
                          ("Pink Refractor", 250), ("Aqua RayWave", 199), ("Blue Refractor", 150),
                          ("Green Refractor", 99), ("Purple Refractor", 75), ("Gold Refractor", 50),
                          ("Pearl Refractor", 30), ("Orange Refractor", 25), ("Black", 10), ("Red", 5)],
    "2025 Topps Chrome": [("Rainbow Refractor", None), ("Shimmer Refractor", 250),
                          ("Wave Refractor", 199), ("Striped Rainbow Refractor", 150),
                          ("Green Refractor", 99), ("Pink Refractor", 75),
                          ("Yellow Refractor", 50), ("Orange Refractor", 25)],
}
PLANS = ["Keep (PC)", "Sell", "Evaluate", "Evaluate", "Grade candidate"]


def make_sample(rows=36, seed=2026):
    rng = random.Random(seed)
    real, _ = load_inventory()
    # Only real character / card-number pairs from the base checklist.
    checklist = (real[real["card_number"].fillna("").str.fullmatch(r"\d+")]
                 .drop_duplicates(["set_name", "character"])
                 [["set_name", "character", "card_number"]].values.tolist())
    rng.shuffle(checklist)

    cards = []
    for set_name, character, number in checklist[:rows]:
        roll = rng.random()
        parallel, run, card_type, grade = "", None, "Base", "Raw"
        if roll < 0.70:
            parallel, run = rng.choice(PARALLELS[set_name])
            card_type = "Parallel / Refractor"
        elif roll < 0.80:
            grade = rng.choice(["PSA 10", "PSA 9", "CGC 10"])
        serial = f"{rng.randint(1, run)}/{run}" if run else ""
        quantity = rng.choices([1, 2, 3], weights=[75, 20, 5])[0]
        added = date(2025, 10, 1) + timedelta(days=rng.randint(0, 430))
        cards.append([set_name, character, number, card_type, parallel, serial, "",
                      grade, quantity, rng.choice(PLANS), added.isoformat()])
    return pd.DataFrame(cards, columns=list(COLUMNS))


def price_sample(sample):
    """Look up eBay asking prices for each kind of sample card."""
    cards, _ = load_template(text=sample.to_csv(index=False))
    token = ebay_prices.get_ebay_token()
    searched, rows = {}, []
    for _, card in ebay_prices.kinds_of_cards(cards).iterrows():
        row = {"price_key": ebay_prices.price_key(card), "looked_up": date.today().isoformat()}
        row.update(ebay_prices.price_one_card(token, card, searched))
        rows.append(row)
        print(f"{row['search_phrase'][:70]:<70} {row['asking_price'] or row['note']}")
    return pd.DataFrame(rows)


if __name__ == "__main__":
    sample = make_sample()
    sample.to_csv(SAMPLE_FILE, index=False)
    print(f"Saved {SAMPLE_FILE.name}: {len(sample)} made-up cards")
    prices = price_sample(sample)
    prices.to_csv(SAMPLE_PRICES_FILE, index=False)
    print(f"Saved {SAMPLE_PRICES_FILE.name}: {prices['asking_price'].notna().sum()} of {len(prices)} priced")
