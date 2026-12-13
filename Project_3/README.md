# AI-Powered Trading Card Inventory Manager

A web app for tracking a VeeFriends trading card collection (2025 and 2026 Topps Chrome).
It shows what the collection holds and its approximate value, and it answers questions about it in
plain English using a large language model (Claude). It also watches eBay every day for cards
that could be worth selling.

Built for my CS676 (AI/ML) final project with Python, pandas, Streamlit, Plotly, the Claude API
and the eBay Browse API.

> **Try it without any setup of your own data:** the app opens with a **made-up sample
> collection** (`sample_collection.csv`). It is randomly generated and is nobody's real collection.

---

## Why I chose this project

The reasons for this project are set out in my
[project proposal](https://github.com/chrisiacodon/CS_676/blob/main/CS676%20Project%203%20Proposal.docx).
In short:

VeeFriends is a collectible brand created by Gary Vaynerchuk, with hundreds of illustrated
characters that represent positive traits and values. It has expanded into trading cards made
with Topps. Like sports cards, they come in different sets, editions and rarity levels, so
managing a collection gets complicated as it grows. I wanted an AI-powered tool that lets a
collector **organize, search and analyze a collection using natural language**, built on data
from my own collection.

The proposal had three goals, all met:

| Proposal goal | Where it is in the app |
|---|---|
| **Inventory management**: import and organize card data | Spreadsheet loader and cleaning, the import template, the All cards page |
| **Natural-language queries** with an LLM | The 💬 Ask AI page, tested with predefined questions (`evaluate.py`) |
| **Collection analysis**: summaries and visualizations by set, rarity and character, and collection completeness | Overview, Rarity & card types, Characters & timeline, and Set completeness pages |

**Changes from the proposal:**

- **Purchase prices were left out on purpose.** The proposal mentioned purchase prices and
  total spending. I decided my costs should stay private, so they are removed when the data
  is loaded and never reach the app, the AI or GitHub.
- **Two "future enhancements" were added:** *market valuation* (eBay asking prices, daily
  sell alerts) and a first step toward *card identification* (an AI prompt that turns a list
  or photos of cards into the import template).
- **The scope was narrowed** to 2025 and 2026 Topps Chrome, the sets that make up most of the
  collection.

## What it does

| Page | What you see |
|---|---|
| 🏠 Overview | Total estimated value, card counts, and one chart of value split by rarity |
| 💰 Value | The most valuable cards and value by set |
| 💎 Rarity & card types | Cards by set, by rarity (1/1, /10, /50 …) and by card type |
| 🐾 Characters & timeline | The 15 characters with the most cards, and cards added each week |
| ✅ Set completeness | Which insert-set cards are owned or missing (from the inventory's checklist tabs) |
| 📋 All cards | Searchable table with a public eBay photo of each card, plus a "Look at a card" viewer |
| 👯 Duplicates | Extra copies that could be traded or sold |
| 🔔 Sell alerts | Cards whose eBay asking price is at or above a threshold (default $100), with new and jumping prices flagged |
| 💬 Ask AI | Questions about the collection in plain English, e.g. *"How many 1/1s do I have?"* |

The sidebar has filters (set, rarity, card type, grade, search) that apply to the collection pages.

## Where AI is used

1. **Ask AI (question answering).** The card table (without any costs) is sent to Claude
   (`claude-opus-5-5`) together with instructions: count cards by quantity, use only the
   table, lead with the answer, and say so when a question can't be answered from the data.
   The chat remembers earlier questions, so follow-ups like *"and which of those is worth the most?"* work.
2. **Accuracy testing (`evaluate.py`).** 20 test questions whose correct answers are computed
   with pandas, so the AI is graded against known facts and not against itself:

   | Kind of question | Tests | Passed |
   |---|---|---|
   | Counting (e.g. cards of a character, rarity, set) | 12 | 12 |
   | Looking up specific cards | 3 | 3 |
   | Value (totals, most valuable) | 3 | 3 |
   | Should refuse (e.g. "what did I pay?", not in the data) | 2 | 2 |
   | **Total** | **20** | **20 (100%)** |

   Each answer was also read by hand to confirm the passes were real.
   Results are written to `eval_results.csv`.
3. **AI-filled import template.** Anyone can download a standard template from the app and
   let an AI assistant fill it in from a list or photos of their cards, using a ready-made
   prompt (see *Use your own collection* below).

## Technologies and tools

| Tool | Used for |
|---|---|
| **Python 3.13** | Everything |
| **pandas** | Loading, cleaning and summarizing the card data; computing the correct answers for the AI test |
| **openpyxl** | Reading the Excel inventory and building the import template |
| **Streamlit** | The web app (pages, sidebar filters, chat, file upload) |
| **Plotly** | Interactive charts |
| **Claude API** (`anthropic` SDK, model `claude-opus-5-5`) | Answering questions about the collection; prompt caching keeps repeated questions fast and cheap |
| **eBay Browse API** (`requests`) | Current asking prices and card photos |
| **python-dotenv** | Keeping API keys in a private `.env` file |
| **macOS launchd** | Running the eBay check automatically every day at 9 AM |
| **Git and GitHub** | Version control and sharing |
| **Claude Code** | AI coding assistant used while building the project |

## How the values work (please read)

Values are **approximate eBay asking prices**: the median Buy It Now price of matching
listings (the lowest price if there are only 1 or 2). Each value has a confidence
(high = 5+ matching listings, medium = 3–4, low = 1–2).

**Asking prices are usually higher than what cards actually sell for.** Sold prices would be
better, but eBay only offers sold-price data to approved partners, and scraping eBay's website
is against its rules. The Sell alerts page links to each card's sold listings on eBay so you
can check real sales before listing a card.

The card photos are public eBay listing photos of the same card, not photos of the owner's
copies, and occasionally show a different version.

## Privacy

- **What was paid is never shown or sent anywhere.** The loader drops every cost column and
  the Notes column before anything reaches the app or the AI.
- **API keys stay on your computer** in a `.env` file, which `.gitignore` keeps out of GitHub.
- The real inventory spreadsheet and its prices are also kept out of GitHub (`.gitignore`);
  only the made-up sample is shared.

---

## Setup

You need Python 3.11 or newer.

```bash
# 1. Get the code and go into the folder
git clone <this repository's URL>
cd <folder name>

# 2. Create a virtual environment and install the packages
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Start the app
streamlit run app.py
```

The app opens in your browser (usually http://localhost:8501) with the sample collection.
Stop it with **Control + C** in the terminal.

### API keys (optional)

The collection pages work without any keys. For the AI and eBay features, copy
`.env.example` to a new file named `.env` and fill in:

| Key | Needed for | Where to get it |
|---|---|---|
| `ANTHROPIC_API_KEY` | 💬 Ask AI, `evaluate.py` | https://console.anthropic.com |
| `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET` | Looking up prices and photos, Sell alerts | https://developer.ebay.com (Production keyset) |

## Use your own collection

1. In the sidebar, open **Import a spreadsheet** → **⬇️ Download the template**.
2. Fill in the *My Cards* sheet, or click **🤖 Get the AI prompt**, paste it into an AI chat,
   and add your card list or photos at the end.
3. Upload the filled-in template (or a `.csv`), or paste the AI's table into the box.
4. To get values for cards that haven't been priced yet, go to **🔔 Sell alerts** →
   **Check eBay now** (needs eBay keys).

Only 2025 and 2026 Topps Chrome cards are included; other rows are skipped with a note.

## Daily sell-alert check (Mac, optional)

`alerts.py` looks up every card on eBay again, saves the prices to a history file, and sends
a Mac notification when a card newly crosses the threshold or jumps 20% or more.

```bash
python alerts.py                 # run the check once
```

To run it every day at 9 AM: edit `daily_check.plist` (replace `/PATH/TO/PROJECT` and
`YOUR_NAME`), then:

```bash
cp daily_check.plist ~/Library/LaunchAgents/com.veefriends.dailycheck.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.veefriends.dailycheck.plist
# to turn it off:
launchctl bootout gui/$(id -u)/com.veefriends.dailycheck
```

## Files

| File | What it does |
|---|---|
| `app.py` | The Streamlit web app (pages, sidebar, import) |
| `data_loader.py` | Reads and cleans the inventory spreadsheet; drops all cost columns |
| `charts.py` | Plotly charts, dark theme |
| `ebay_prices.py` | eBay asking-price and photo lookup (`prices.csv`, `price_history.csv`) |
| `alerts.py` | Sell alerts and the daily check |
| `ai_questions.py` | Sends questions and the card table to Claude |
| `evaluate.py` | 20-question accuracy test for the AI |
| `template.py` | The import template, its AI prompt, and the template reader |
| `make_sample_data.py` | Builds the made-up `sample_collection.csv` and `sample_prices.csv` |
| `make_no_cost_copy.py` | Makes a copy of the inventory spreadsheet with all costs removed |
| `.streamlit/config.toml` | The app's dark theme |

## Results and conclusions

**Results**

- **The AI answered 20 of 20 test questions correctly (100%)**, covering counting, card
  lookups, values, and questions it should refuse. The test was run on two versions of the
  real inventory (294 and 322 cards), and both scored 20 of 20.
- **eBay pricing found a value for 219 of 258 kinds of card (85%).** 76 of those prices are
  high confidence (5+ listings), 64 medium and 79 low. Cards with no value are mostly rare
  1/1s and graded cards with no current listings.
- **The daily check runs on its own** every morning, saves a price history, and flags cards
  that newly cross $100 or jump 20% or more.
- **The import template** let a made-up collection, written as an AI-style table, load
  correctly. Missing details were filled in with sensible defaults, and invalid rows were
  skipped with a clear note.

**Conclusions**

- **Giving the LLM the whole table worked better than expected.** For a collection of a few
  hundred cards, sending the full (cost-free) table with clear instructions was enough to
  get accurate counts and lookups. No database or search step was needed. A much larger
  collection would need a different approach, such as letting the model run pandas queries.
- **Testing against pandas answers was essential.** Writing the correct answers in code made
  it possible to check the AI's accuracy objectively instead of judging answers by eye. The
  instructions spell out the tricky parts, such as counting copies (the Qty column) rather
  than rows.
- **Data quality matters more than the model.** The hardest parts were cleaning the
  spreadsheet and matching eBay listing titles to the right card. Asking prices are only an
  estimate, and sold prices, which aren't available to individual developers, would be more
  accurate.
- **Privacy was built in from the start.** Purchase costs are removed when the data is loaded,
  so they can't reach the app, the AI or GitHub.

## Limitations

- Values are asking prices, not sold prices (see above), and some cards have no matching
  listings, so they have no value.
- eBay matching uses listing titles, so an occasional price or photo belongs to a slightly
  different card.
- `evaluate.py` and *Set completeness* use the full inventory spreadsheet format, which isn't
  included in this repository for privacy; imported templates have no set checklists.
- The AI can be wrong. The test above measures how often it is right on known questions.
