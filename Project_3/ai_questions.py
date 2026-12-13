"""
ai_questions.py - answer plain-English questions about the collection with Claude.

How it works:
  1. The card table is turned into CSV text (like a small spreadsheet in text form).
  2. That text goes to Claude along with instructions and your question.
  3. Claude reads the table and writes an answer.

Privacy: only the columns listed in COLUMNS_FOR_AI are sent. Purchase costs
are never in the card table to begin with (data_loader.py drops them).

Credentials: put ANTHROPIC_API_KEY=... in the .env file (never uploaded to GitHub).

Try it from the terminal:
    python ai_questions.py "How many 1/1s do I have?"
"""

import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv

# Read ANTHROPIC_API_KEY from .env in the project folder.
load_dotenv(Path(__file__).parent / ".env")

MODEL = "claude-opus-5-5"

# The only columns Claude gets to see, with plain-English names.
COLUMNS_FOR_AI = {
    "character": "character",
    "set_name": "set",
    "card_number": "card_number",
    "card_type": "card_type",
    "parallel": "parallel",
    "serial": "serial",
    "print_run": "print_run",
    "rarity": "rarity",
    "grade": "grade",
    "quantity": "quantity",
    "asking_price": "ebay_asking_price_each",
    "confidence": "price_confidence",
    "plan": "plan",
    "purchase_date": "date_added",
}

INSTRUCTIONS = """You answer questions about one person's VeeFriends trading card collection \
(2025 and 2026 Topps Chrome only). The collection is the CSV table below. Each row is one \
kind of card; the quantity column says how many copies they own, so count cards by adding up \
quantity, not by counting rows.

Column notes:
- print_run: how many copies of that card exist (blank = not numbered). serial is which copy, e.g. 3/5.
- rarity: 1/1, Ultra Rare (/10 or less), Very Rare (/11 to /50), Rare (/51 to /250), \
Numbered (/251 or more), Unnumbered.
- ebay_asking_price_each: approximate current eBay Buy It Now asking price for one copy \
(blank = no price found). Collection value = asking price x quantity. Asking prices are \
usually higher than what cards actually sell for.
- A duplicate means the same set + character + card_number + parallel + grade with a total \
quantity above 1.

Rules:
- Use only the table. If the table can't answer the question, say so.
- Be exact with counts and totals. Work them out carefully before answering.
- Keep answers short: lead with the answer, then a brief list if it helps. Use $ for money.
- You don't know what the owner paid for anything; don't guess.

<collection>
{table}
</collection>"""


def cards_as_text(cards):
    """Turn the card table into CSV text with only the allowed columns."""
    table = cards[list(COLUMNS_FOR_AI)].rename(columns=COLUMNS_FOR_AI)
    table["date_added"] = table["date_added"].dt.strftime("%Y-%m-%d")
    return table.to_csv(index=False)


def ask(question, cards, history=None):
    """Send a question to Claude and return its answer as text.

    history is a list of earlier {"role": ..., "content": ...} turns, so
    follow-up questions like "which of those is worth the most?" work.
    """
    messages = list(history or []) + [{"role": "user", "content": question}]

    response = anthropic.Anthropic().beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "medium"},
        # The card table is the same every time, so Claude caches it:
        # follow-up questions are faster and cheaper.
        system=[{
            "type": "text",
            "text": INSTRUCTIONS.format(table=cards_as_text(cards)),
            "cache_control": {"type": "ephemeral"},
        }],
        messages=messages,
        # If Claude's safety check declines a question, try a backup model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )

    if response.stop_reason == "refusal":
        return "Sorry, Claude declined to answer that question."
    answer = "".join(block.text for block in response.content if block.type == "text")
    if response.stop_reason == "max_tokens":
        answer += "\n\n(The answer was cut off because it got too long.)"
    return answer


def friendly_error(error):
    """Turn an error from the Claude API into a message a person can act on."""
    if isinstance(error, anthropic.AuthenticationError) or "authentication" in str(error).lower():
        return (
            "Claude couldn't sign in. Add your key to the .env file as "
            "ANTHROPIC_API_KEY=... (get one at console.anthropic.com), then restart the app."
        )
    if isinstance(error, anthropic.RateLimitError):
        return "Too many questions at once. Wait a minute and try again."
    if isinstance(error, anthropic.APIConnectionError):
        return "Couldn't reach Claude. Check your internet connection."
    if isinstance(error, anthropic.APIStatusError):
        return f"Claude returned an error ({error.status_code}): {error.message}"
    return f"Something went wrong: {error}"


if __name__ == "__main__":
    from data_loader import load_inventory
    from ebay_prices import add_prices

    question = " ".join(sys.argv[1:]) or "How many cards do I have?"
    cards, _ = load_inventory()
    try:
        print(ask(question, add_prices(cards)))
    except Exception as error:
        print(friendly_error(error))
