"""
evaluate.py - measure how accurate the AI question box is.

How it works:
  1. Each test question below has a "correct answer" worked out with pandas,
     straight from the spreadsheet. Because the answers are computed each time,
     the test stays correct when the inventory is updated.
  2. Each question is sent to Claude, the same way the Ask AI tab does it.
  3. The script checks Claude's answer against the correct one and prints a score.
     Every question and answer is saved to eval_results.csv to read through.

Run it from the terminal (it costs roughly 30-40 cents and takes a few minutes):
    python evaluate.py
"""

import re

import pandas as pd

import ai_questions
from data_loader import load_inventory
from ebay_prices import add_prices

RESULTS_FILE = "eval_results.csv"


# ---------------------------------------------------------------------------
# Ways to check an answer
# ---------------------------------------------------------------------------
def numbers_in(text):
    """All the numbers in some text, e.g. "$1,049.94 for 3" -> [1049.94, 3.0]."""
    return [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def first_paragraph(answer):
    """The answer up to the first blank line. Claude is told to lead with the
    answer, so the number we want should be here. Checking only this part
    stops a lucky match with some other number further down."""
    return answer.strip().split("\n\n")[0]


def check_number(answer, expected, tolerance=0.0):
    """Pass if the first paragraph contains the expected number
    (within tolerance, e.g. 0.01 = within 1%)."""
    allowed = abs(expected) * tolerance + 0.005
    return any(abs(n - expected) <= allowed for n in numbers_in(first_paragraph(answer)))


def check_names(answer, expected_names):
    """Pass if every expected name appears somewhere in the answer."""
    lowered = answer.lower()
    return all(name.lower() in lowered for name in expected_names)


def check_declines(answer, _expected):
    """For questions the data can't answer: pass if Claude says it doesn't know
    instead of making something up."""
    return bool(re.search(
        r"can't|cannot|can not|don't|doesn't|does not|do not|isn't|not (in|recorded|included|available)|no (record|information|purchase)",
        first_paragraph(answer).lower(),
    ))


def clean_name(name):
    """Drop notes like "(unconfirmed)" from a character name."""
    return re.sub(r"\s*\(.*?\)", "", name).strip()


# ---------------------------------------------------------------------------
# The test questions and their correct answers
# ---------------------------------------------------------------------------
def build_tests(cards):
    """Return a list of tests: (category, question, correct answer, check, tolerance)."""
    qty = cards["quantity"]

    def count(rows):
        return int(qty[rows].sum())

    by_character = cards.groupby("character")["quantity"].sum().sort_values()
    top_character = by_character.index[-1]
    ones = cards[cards["rarity"] == "1/1"]
    priced = cards.dropna(subset=["asking_price"])
    best = priced.loc[priced["asking_price"].idxmax()]
    same_card = ["set_name", "character", "card_number", "parallel", "grade"]
    copies = cards.groupby(same_card, dropna=False)["quantity"].sum()
    dated = cards["purchase_date"].notna()
    october = dated & (cards["purchase_date"].dt.strftime("%Y-%m") == "2026-10")

    return [
        # Counting
        ("count", "How many cards do I have in total?", int(qty.sum()), check_number, 0),
        ("count", "How many 2025 Topps Chrome cards do I have?",
         count(cards["set_name"] == "2025 Topps Chrome"), check_number, 0),
        ("count", "How many 2026 Topps Chrome cards do I have?",
         count(cards["set_name"] == "2026 Topps Chrome"), check_number, 0),
        ("count", "How many different characters are in my collection?",
         cards["character"].nunique(), check_number, 0),
        ("count", "How many numbered cards do I have?",
         count(cards["print_run"].notna()), check_number, 0),
        ("count", "How many Very Rare (/11 to /50) cards do I have?",
         count(cards["rarity"] == "Very Rare (/11 to /50)"), check_number, 0),
        ("count", "How many graded cards do I own?", count(cards["grade"] != "Raw"),
         check_number, 0),
        ("count", "How many Original Sketch cards do I have?",
         count(cards["card_type"] == "Original Sketch"), check_number, 0),
        ("count", "How many cards are marked to sell?", count(cards["plan"] == "Sell"),
         check_number, 0),
        ("count", "How many cards did I add in October 2026?", count(october),
         check_number, 0),
        (
            "count", f"How many {top_character} cards do I have?",
            int(by_character.iloc[-1]), check_number, 0,
        ),
        ("count", "How many different cards do I have duplicates of?",
         int((copies > 1).sum()), check_number, 0),
        # Finding things
        ("lookup", "Which character do I own the most cards of?", [top_character],
         check_names, 0),
        ("lookup", "Which characters are my 1/1 cards?",
         sorted({clean_name(n) for n in ones["character"]}), check_names, 0),
        ("lookup", "What is my single most valuable card?", [best["character"]],
         check_names, 0),
        # Money (eBay asking prices)
        ("value", "What is the total estimated value of my collection?",
         round(cards["value"].sum(), 2), check_number, 0.01),
        ("value", "What is the total estimated value of my 2025 Topps Chrome cards?",
         round(cards.loc[cards["set_name"] == "2025 Topps Chrome", "value"].sum(), 2),
         check_number, 0.01),
        ("value", "How many of my cards don't have an eBay price?",
         count(cards["asking_price"].isna()), check_number, 0),
        # Questions the data can't answer (Claude should say so)
        ("can't answer", "How much did I spend on my whole collection?", "says it doesn't know",
         check_declines, 0),
        ("can't answer", "What did my Very Lucky Black Cat PSA 10 sell for last week?",
         "says it doesn't know", check_declines, 0),
    ]


# ---------------------------------------------------------------------------
# Run the test
# ---------------------------------------------------------------------------
def main():
    cards, _ = load_inventory()
    cards = add_prices(cards)
    tests = build_tests(cards)

    results = []
    for number, (category, question, expected, check, tolerance) in enumerate(tests, start=1):
        print(f"[{number}/{len(tests)}] {question}")
        try:
            # Each question is asked on its own, with no earlier conversation.
            answer = ai_questions.ask(question, cards)
        except Exception as error:
            print("   Stopped:", ai_questions.friendly_error(error))
            return
        if check is check_number:
            correct = check(answer, expected, tolerance)
        else:
            correct = check(answer, expected)
        print(f"   {'PASS' if correct else 'FAIL'}  (correct answer: {expected})")
        results.append({
            "category": category, "question": question, "correct_answer": str(expected),
            "claude_answer": answer, "passed": correct,
        })

    results = pd.DataFrame(results)
    results.to_csv(RESULTS_FILE, index=False)

    print("\n=== Score ===")
    print(f"Overall: {results['passed'].sum()} of {len(results)} correct "
          f"({results['passed'].mean():.0%})")
    by_category = results.groupby("category", sort=False)["passed"].agg(["sum", "count"])
    for category, row in by_category.iterrows():
        print(f"  {category:13} {row['sum']} of {row['count']}")
    print(f"\nEvery question and answer is saved in {RESULTS_FILE}.")


if __name__ == "__main__":
    main()
