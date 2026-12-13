"""
charts.py - the charts shown on the inventory page.

Each function takes the table of cards (already filtered by the sidebar)
and returns one Plotly chart. app.py decides where each chart goes.

Design choices (so the charts stay easy to read):
- One color for most charts. Color is only used when it means something,
  like telling the two sets apart.
- Ranked bars (biggest first) instead of pie charts for comparing groups,
  because bar lengths are much easier to compare than pie slices.
- Hover over any bar to see its exact number.
"""

import pandas as pd
import plotly.graph_objects as go

from data_loader import RARITY_ORDER

# Colors for the black background (chosen to stay readable for color-blind viewers).
PAGE = "#0b0b0b"          # the page background
INK = "#efefef"           # main text
SOFT_INK = "#9c9c9c"      # axis labels and other quieter text
GRID = "#303030"          # faint grid lines
BLUE = "#338ced"
ORANGE = "#e76624"
SET_COLORS = {"2026 Topps Chrome": BLUE, "2025 Topps Chrome": ORANGE}

# One fixed color per rarity, so a rarity keeps its color on every chart.
RARITY_COLORS = dict(zip(RARITY_ORDER, [
    "#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23",
]))


def _style(fig, height):
    """Shared look for every chart: see-through background, quiet axes,
    rounded bar ends, faint grid."""
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=30, t=10, b=10),
        barcornerradius=4,
        bargap=0.35,
        showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=SOFT_INK),
        hoverlabel=dict(font_size=13),
    )
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=False, linecolor="#474747")
    fig.update_yaxes(showgrid=False, linecolor="#474747")
    fig.update_traces(textfont_color=INK, selector=dict(type="bar"))
    return fig


def value_summary(cards):
    """The one summary graphic: a tall bar split by rarity, showing where the
    collection's estimated value comes from. Rarest first, left to right."""
    totals = cards.groupby("rarity", observed=False)["value"].sum().reindex(RARITY_ORDER)
    totals = totals[totals > 0]
    grand_total = totals.sum()
    fig = go.Figure()
    for rarity, amount in totals.items():
        share = amount / grand_total
        fig.add_trace(go.Bar(
            y=[""], x=[amount], orientation="h", name=rarity,
            marker_color=RARITY_COLORS[rarity],
            marker_line=dict(width=2, color=PAGE),   # thin gap between pieces
            # Print the amount on the piece only if there's room for it.
            text=f"${amount:,.0f}<br>{share:.0%}" if share > 0.08 else "",
            textposition="inside", insidetextanchor="middle",
            hovertemplate=f"{rarity}<br>${amount:,.0f} ({share:.0%} of value)<extra></extra>",
        ))
    fig.update_layout(barmode="stack")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig = _style(fig, height=170)
    fig.update_traces(textfont=dict(color="#ffffff", size=15))
    fig.update_layout(
        showlegend=True, barcornerradius=6,
        legend=dict(orientation="h", y=-0.08, x=0, font=dict(color=INK, size=13),
                    traceorder="normal"),
        margin=dict(l=0, r=0, t=0, b=0),
    )
    return fig


def set_split(cards):
    """One bar split into parts: how much of the collection is each set."""
    counts = cards.groupby("set_name")["quantity"].sum().sort_values(ascending=False)
    total = counts.sum()
    fig = go.Figure()
    for set_name, count in counts.items():
        share = count / total
        fig.add_trace(go.Bar(
            y=["Collection"], x=[count], orientation="h", name=set_name,
            marker_color=SET_COLORS.get(set_name, BLUE),
            marker_line=dict(width=2, color=PAGE),
            # The label goes inside the bar only if the piece is wide enough.
            text=f"{set_name}: {count} ({share:.0%})" if share > 0.12 else "",
            textposition="inside", insidetextanchor="middle",
            hovertemplate=f"{set_name}<br>{count} cards ({share:.0%})<extra></extra>",
        ))
    fig.update_layout(barmode="stack")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig = _style(fig, height=90)
    fig.update_traces(textfont=dict(color="#ffffff", size=14))
    return fig


def ranked_bars(counts, label, height=None, money=False):
    """Horizontal bars, biggest at the top. `counts` maps a name to a number.
    money=True writes the numbers as dollars, like $1,234."""
    counts = counts[counts > 0]
    if money:
        text = [f"${v:,.0f}" for v in counts.values]
        hover = "%{y}<br>$%{x:,.2f}" + (f" {label}" if label else "") + "<extra></extra>"
    else:
        text = counts.values
        hover = f"%{{y}}<br>%{{x}} {label}<extra></extra>"
    fig = go.Figure(go.Bar(
        x=counts.values, y=counts.index.astype(str), orientation="h",
        marker_color=BLUE,
        text=text, textposition="outside", cliponaxis=False,
        hovertemplate=hover,
    ))
    if money:
        fig.update_xaxes(tickprefix="$", tickformat=",.0f")
    # Plotly draws the first row at the bottom; reverse so the first is on top.
    fig.update_yaxes(autorange="reversed")
    return _style(fig, height=height or max(220, 32 * len(counts)))


def by_rarity(cards):
    """Cards per rarity group, rarest first (their natural order)."""
    counts = (
        cards.groupby("rarity", observed=False)["quantity"].sum()
        .reindex(RARITY_ORDER).fillna(0).astype(int)
    )
    return ranked_bars(counts, "cards")


def by_card_type(cards):
    """Cards per card type (Refractor, Insert, Autograph...), most first."""
    counts = cards.groupby("card_type")["quantity"].sum().sort_values(ascending=False)
    return ranked_bars(counts, "cards")


def top_characters(cards, how_many=15):
    """The characters you own the most cards of."""
    counts = (
        cards.groupby("character")["quantity"].sum()
        .sort_values(ascending=False).head(how_many)
    )
    return ranked_bars(counts, "cards")


def added_over_time(cards):
    """Cards added each week, using the purchase date.

    Returns the chart and how many cards have no date (they can't be placed).
    """
    dated = cards[cards["purchase_date"].notna()]
    undated = int(cards.loc[cards["purchase_date"].isna(), "quantity"].sum())
    # Group dates into weeks that start on Monday.
    week = dated["purchase_date"].dt.to_period("W-SUN").dt.start_time
    weekly = dated.groupby(week)["quantity"].sum()
    fig = go.Figure(go.Bar(
        x=weekly.index, y=weekly.values, marker_color=BLUE,
        hovertemplate="Week of %{x|%b %d, %Y}<br>%{y} cards added<extra></extra>",
    ))
    fig = _style(fig, height=300)
    # For an up-and-down bar chart, the grid lines go across instead.
    fig.update_xaxes(showgrid=False, tickformat="%b %d")
    fig.update_yaxes(showgrid=True, gridcolor=GRID, title="Cards")
    return fig, undated


GRAY_TRACK = "#262626"


def set_completeness(checklists):
    """One row per set: a gray track (the whole set) with a blue fill
    (the share you own), and "owned of total" written at the end."""
    summary = checklists.groupby("set_name", sort=False).agg(
        total=("card_number", "count"), owned=("owned", "sum"),
    )
    percent = summary["owned"] / summary["total"] * 100
    labels = [f"{o} of {t}" for o, t in zip(summary["owned"], summary["total"])]

    fig = go.Figure()
    fig.add_trace(go.Bar(  # the track: always 100%
        x=[100] * len(summary), y=summary.index, orientation="h",
        marker_color=GRAY_TRACK, hoverinfo="skip",
    ))
    fig.add_trace(go.Bar(  # the part you own
        x=percent, y=summary.index, orientation="h", marker_color=BLUE,
        text=labels, textposition="outside", cliponaxis=False,
        customdata=labels,
        hovertemplate="%{y}<br>%{customdata} cards owned (%{x:.0f}%)<extra></extra>",
    ))
    fig.update_layout(barmode="overlay")
    fig.update_xaxes(range=[0, 100], ticksuffix="%", showgrid=False)
    fig.update_yaxes(autorange="reversed")
    fig = _style(fig, height=max(200, 48 * len(summary)))
    fig.update_layout(margin=dict(l=10, r=80, t=10, b=10))  # room for "20 of 20"
    return fig


def copies_per_card(checklist_for_one_set):
    """How many copies you have of each card in one set, in checklist order.
    Cards you don't own show as a 0 bar labeled "missing"."""
    data = checklist_for_one_set
    labels = [str(c) if c > 0 else "missing" for c in data["copies"]]
    fig = go.Figure(go.Bar(
        x=data["card_number"], y=data["copies"], marker_color=BLUE,
        text=labels, textposition="outside", cliponaxis=False,
        customdata=data["name"],
        hovertemplate="%{x} %{customdata}<br>%{y} copies<extra></extra>",
    ))
    fig = _style(fig, height=320)
    fig.update_xaxes(showgrid=False, type="category")
    fig.update_yaxes(showgrid=True, gridcolor=GRID, title="Copies")
    return fig


# ---------------------------------------------------------------------------
# Value charts (use the eBay asking prices added by ebay_prices.add_prices)
# ---------------------------------------------------------------------------

def most_valuable(cards, how_many=15):
    """The kinds of card with the highest asking price for one copy.
    Copies of the same card are shown once, with "(x3)" if you have 3."""
    priced = cards[cards["asking_price"].notna()]
    kinds = priced.groupby("short_name").agg(
        price=("asking_price", "first"),
        copies=("quantity", "sum"),
        confidence=("confidence", "first"),
    ).sort_values("price", ascending=False).head(how_many)
    labels = [f"{name} (x{n})" if n > 1 else name for name, n in zip(kinds.index, kinds["copies"])]
    fig = go.Figure(go.Bar(
        x=kinds["price"], y=labels, orientation="h", marker_color=BLUE,
        text=[f"${p:,.0f}" for p in kinds["price"]], textposition="outside", cliponaxis=False,
        customdata=kinds["confidence"],
        hovertemplate="%{y}<br>$%{x:,.2f} each<br>Confidence: %{customdata}<extra></extra>",
    ))
    fig.update_xaxes(tickprefix="$", tickformat=",.0f")
    fig.update_yaxes(autorange="reversed")
    fig = _style(fig, height=max(220, 32 * len(kinds)))
    fig.update_layout(margin=dict(l=10, r=60, t=10, b=10))
    return fig


def value_by(cards, column, order=None):
    """Total estimated value per group (like per set or per rarity).
    `order` keeps a natural order (rarest first); otherwise biggest first."""
    totals = cards.groupby(column, observed=False)["value"].sum()
    totals = totals.reindex(order).fillna(0) if order else totals.sort_values(ascending=False)
    fig = ranked_bars(totals, "", money=True)
    fig.update_layout(margin=dict(l=10, r=60, t=10, b=10))
    return fig
