"""The Schwab Trading Activity Index (STAX): a card on the sentiment page (local
`/sentiment`) and its published copy (surveys.bluemagicai.com), under the BofA card.
Added 2026-12-16 at the user's request.

**Why it is here.** It is behaviour, not opinion: Schwab scores the positions and trades
of a sample of its retail accounts each month and publishes the median. The surveys above
it record what people say. Schwab's quarterly client survey is left out on purpose: it
overlaps AAII's votes and comes out weeks after it is taken.

**Where the numbers come from.** Schwab's monthly press release, sent over Business Wire.
Schwab's own sites refuse automated reads and no history download was found, so
`schwab_stax.csv`, beside this file, holds one row a month typed from the syndicated
releases, each with its link. Every score but the newest is restated by the next month's
release, and they agree. The rows from August 2025 were checked against the release text;
the six before it were read from search extracts of the linked releases, which is why
their stock names are blank.

**Keeping it current.** The release comes on a Monday early in the next month. Add a row
(score, then the tickers under "Popular names bought" and "Names net sold", in the order
printed), check its "from" figure against the row above, commit, and pull on the VPS; the
nightly job does the rest.

Three blocks: the score, its change each month, and the names in the newest release.
There is no percentile: two years of months is too short to rank against.
"""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components import bofa_card
from components.plot_colors import hex_to_rgba

DATA = Path(__file__).resolve().parent / "schwab_stax.csv"
#: Months in the score block and in the change block.
MONTHS, CHANGE_MONTHS = 36, 13
COLOR = "#e0a458"

TITLE = "Schwab Trading Activity Index (STAX)"
SUBTITLE = ("What Schwab's retail clients did with their money each month: how much stock "
            "exposure they carried, and the names they bought and sold.")
HOW_TO_READ = ("Schwab scores the holdings and trades of a sample of its client accounts "
               "each month and publishes the middle score. Higher means clients held and "
               "bought more stock exposure, lower means they pulled back. It measures what "
               "they did, where AAII's votes measure what they say. The names are the five "
               "Schwab lists as popular buys and the five as net sells among single "
               "stocks; funds are not in the lists. The formula is Schwab's own and not "
               "published. The numbers are typed in from its monthly press release and "
               "start here in February 2025, too short a history for percentiles.")
SOURCE = "Schwab Trading Activity Index (Charles Schwab press releases)"


@dataclass(frozen=True)
class Stax:
    """`frame`: the last MONTHS months, oldest first, indexed by month start, with score,
    change (points from the month before), bought and sold. `last`: the newest month."""
    frame: pd.DataFrame
    last: pd.Timestamp


def read(path=DATA):
    """The card's numbers, or None when the file is missing or empty."""
    if not Path(path).exists():
        return None
    df = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    if df.empty:
        return None
    df["change"] = df["score"].diff()
    return Stax(frame=df.tail(MONTHS), last=df.index[-1])


def score_figure(stax):
    """The score by month. Only the high, the low and the newest carry their number: a
    label on every month would overlap at this width."""
    score = stax.frame["score"]
    named = {int(score.argmax()), int(score.argmin()), len(score) - 1}
    fig = go.Figure(go.Scatter(
        x=list(range(len(score))), y=score.to_numpy(), mode="lines+markers+text",
        line=dict(color=COLOR, width=2),
        marker=dict(color=COLOR, size=[7 if i in named else 4 for i in range(len(score))]),
        text=[f"{v:.1f}" if i in named else "" for i, v in enumerate(score)],
        # Under the point where the line comes down to it, or the number sits on the line.
        textposition=["bottom center" if i == score.argmin()
                      or (i and score.iloc[i] < score.iloc[i - 1]) else "top center"
                      for i in range(len(score))], cliponaxis=False,
        textfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10),
        customdata=[f"{d:%b %Y}" for d in score.index],
        hovertemplate="STAX %{y:.2f}<extra>%{customdata}</extra>"))
    bofa_card._finish(fig, "STAX score", score.index)
    # Every third month, counted back from the newest so the last point is always dated.
    ticks = list(range(len(score) - 1, -1, -3))[::-1]
    fig.update_xaxes(tickvals=ticks, ticktext=[f"{score.index[i]:%b}<br>{score.index[i]:%Y}"
                                               for i in ticks])
    low, high = float(score.min()), float(score.max())
    fig.update_yaxes(range=[low - 0.2 * (high - low or 1), high + 0.2 * (high - low or 1)])
    return fig


def change_figure(stax):
    """Points gained or lost each month."""
    change = stax.frame["change"].dropna().tail(CHANGE_MONTHS)
    fig = go.Figure(go.Bar(
        x=list(range(len(change))), y=change.to_numpy(),
        marker=dict(color=[hex_to_rgba(COLOR, 0.8 if v >= 0 else 0.35) for v in change]),
        text=[f"{v:+.1f}" for v in change], textposition="outside", cliponaxis=False,
        outsidetextfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10), textangle=0,
        customdata=[f"{d:%b %Y}" for d in change.index],
        hovertemplate="%{y:+.2f} points<extra>%{customdata}</extra>"))
    bofa_card._finish(fig, "Change from the month before, points", change.index)
    fig.add_hline(y=0, line=dict(color=vc.TEXT_COLOR, width=1))
    fig.update_yaxes(range=[min(0.0, float(change.min())) * 1.25 - 0.5,
                            max(0.0, float(change.max())) * 1.25 + 0.5])
    return fig


def names_figure(stax):
    """The newest release's two lists of single stocks, side by side."""
    new = stax.frame.iloc[-1]
    # An empty invisible trace: Plotly draws no axes, so no text, on a figure without one.
    fig = go.Figure(go.Scatter(x=[None], y=[None], hoverinfo="skip"))
    bofa_card._finish(fig, f"Single stocks named, {stax.last:%b %Y}", stax.frame.index[:0])
    fig.update_xaxes(range=[0, 1], showticklabels=False)
    fig.update_yaxes(range=[6, -0.6])
    for x, head, names in ((0.04, "Bought", new["bought"]), (0.54, "Sold", new["sold"])):
        names = [] if pd.isna(names) else str(names).split()
        for row, text, color in ((0, head, vc.TEXT_COLOR),
                                 *((i, n, vc.BRIGHTER_TEXT_COLOR)
                                   for i, n in enumerate(names or ["none listed"], start=1))):
            fig.add_annotation(x=x, y=row, xref="x", yref="y", xanchor="left", text=text,
                               showarrow=False, font=dict(size=11 if row == 0 else 13, color=color))
    return fig


def figures(stax):
    """The card's three blocks, (score, change, names)."""
    return score_figure(stax), change_figure(stax), names_figure(stax)
