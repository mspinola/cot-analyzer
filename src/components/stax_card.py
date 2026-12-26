"""The Schwab Trading Activity Index (STAX): a card on the sentiment page (local
`/sentiment`) and its published copy (sentiment.bluemagicai.com), under the BofA card.
Added 2026-12-16 at the user's request; the bought and sold history 2026-12-21.

**Why it is here.** It is behaviour, not opinion: Schwab scores the positions and trades
of a sample of its retail accounts each month and publishes the median. The surveys above
it record what people say. Schwab's quarterly client survey is left out on purpose: it
overlaps AAII's votes and comes out weeks after it is taken.

**Where the numbers come from.** Schwab's monthly press release: the score, and the five
single stocks its clients bought most and the five they net sold. The live file is
`social/schwab_stax/stax.csv` in the marketdata store, which
`scripts/collect_schwab_stax.py` writes on the Windows producer from the JSON feed behind
Schwab's press room (the pages themselves refuse scripts) and the store's sync mirrors to
the Mac and the VPS. `schwab_stax.csv`, beside this file, is the history the same script
read on 2026-12-21, every release since the launch in January 2024 (November 2023 is the
launch release's "from" score, without names). It seeds the store file on the first run
and stands in for it wherever the store has none, as in tests.

**Keeping it current.** The release comes on a Monday early in the next month; the
Windows task `schwab stax` (`server-side/windows/schwab-stax.cmd`) runs the collector on
Mondays and Tuesdays and mirrors the store, and the nightly surveys publish does the rest.

Four blocks, two by two: the score, its change each month, and the bought and the sold
lists month by month, with the names that came up most often across the whole history.
There is no percentile: three years of months is too short to rank against.
"""
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components import aaii_votes, bofa_card
from components.plot_colors import hex_to_rgba

#: The history as read on 2026-12-21: the store file's seed, and its stand-in.
DATA = Path(__file__).resolve().parent / "schwab_stax.csv"
#: The live file, under the marketdata store.
STORE_FILE = Path("social") / "schwab_stax" / "stax.csv"
COLUMNS = ("month", "published", "score", "bought", "sold", "source")
#: Months in the score block, in the change block, and in each list block.
MONTHS, CHANGE_MONTHS, LIST_MONTHS = 36, 13, 12
#: Names in each list block's "most often" line.
TOP = 5
COLOR = "#e0a458"
BOUGHT_COLOR, SOLD_COLOR = "#6cc28f", "#d9776b"

TITLE = "Schwab Trading Activity Index (STAX)"
SUBTITLE = ("What Schwab's retail clients did with their money each month: how much stock "
            "exposure they carried, and the names they bought and sold.")
HOW_TO_READ = ("Schwab scores the holdings and trades of a sample of its client accounts "
               "each month and publishes the middle score. Higher means clients held and "
               "bought more stock exposure, lower means they pulled back. It measures what "
               "they did, where AAII's votes measure what they say. The lower blocks are the "
               "five single stocks Schwab lists as popular buys and the five it lists as "
               "net sold, month by month, newest on top (funds are not in the lists). A "
               "name in colour is one of the five that came up most often in that list "
               "since the index began, counted under the table. The formula is Schwab's "
               "own and not published. The numbers are read from its monthly press "
               "release and start here at the index's launch, late 2023: too short a "
               "history for percentiles.")
SOURCE = "Schwab Trading Activity Index (Charles Schwab press releases)"


@dataclass(frozen=True)
class Stax:
    """`frame`: the last MONTHS months, oldest first, indexed by month start, with score,
    change (points from the month before), bought and sold. `history`: every month the
    same way. `last`: the newest month."""
    frame: pd.DataFrame
    last: pd.Timestamp
    history: pd.DataFrame


def store_path(store=None):
    """The live file under `store` (default $MARKETDATA_STORE), or None without a store."""
    store = store or os.environ.get("MARKETDATA_STORE")
    return Path(store).expanduser() / STORE_FILE if store else None


def source_path(store=None):
    """The file to read: the store's when it has one, else the seed beside this file."""
    live = store_path(store)
    return live if live is not None and live.is_file() else DATA


def read(path=None, store=None):
    """The card's numbers from `path` (default `source_path(store)`), or None when the
    file is missing or empty."""
    path = path or source_path(store)
    if not Path(path).exists():
        return None
    df = pd.read_csv(path, parse_dates=["month"]).set_index("month").sort_index()
    if df.empty:
        return None
    df["change"] = df["score"].diff()
    return Stax(frame=df.tail(MONTHS), last=df.index[-1], history=df)


def names(cell):
    """A list cell as its tickers; a blank cell has none."""
    return [] if pd.isna(cell) else str(cell).split()


def most_often(stax, column):
    """[(ticker, months)] of the TOP names in `column` ("bought" or "sold") over the whole
    history, most months first, ties in order of their latest month (newest first)."""
    seen = {}
    for i, cell in enumerate(stax.history[column]):
        for n in names(cell):
            count, _ = seen.get(n, (0, 0))
            seen[n] = (count + 1, i)
    return [(n, c) for n, (c, _) in sorted(seen.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))][:TOP]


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


def list_figure(stax, column):
    """One list ("bought" or "sold") month by month, newest on top, the names that came up
    most often across the history in colour, and their counts under the table."""
    color = BOUGHT_COLOR if column == "bought" else SOLD_COLOR
    head = "Popular names bought" if column == "bought" else "Names net sold"
    rows = stax.history[column].dropna().tail(LIST_MONTHS).iloc[::-1]
    top = most_often(stax, column)
    keep = {n for n, _ in top}
    # An empty invisible trace: Plotly draws no axes, so no text, on a figure without one.
    fig = go.Figure(go.Scatter(x=[None], y=[None], hoverinfo="skip"))
    bofa_card._finish(fig, f"{head}, by month", stax.frame.index[:0])
    fig.update_layout(height=bofa_card.HEIGHT + 110, margin=dict(b=8))
    fig.update_xaxes(range=[0, 1], showticklabels=False)
    fig.update_yaxes(range=[len(rows) + 1.6, -0.6])
    for r, (month, cell) in enumerate(rows.items()):
        newest = r == 0
        fig.add_annotation(x=0, y=r, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f"{month:%b %y}", font=dict(size=10, color=vc.TEXT_COLOR))
        text = " ".join(f"<span style='color:{color}'>{n}</span>" if n in keep else n
                        for n in names(cell))
        fig.add_annotation(x=0.17, y=r, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f"<b>{text}</b>" if newest else text,
                           font=dict(size=12 if newest else 11, color=vc.BRIGHTER_TEXT_COLOR))
    first = stax.history[column].dropna().index[0]
    fig.add_annotation(x=0, y=len(rows) + 0.9, xref="x", yref="y", xanchor="left",
                       align="left", showarrow=False, font=dict(size=10, color=vc.TEXT_COLOR),
                       text=f"Most months since {first:%b %Y}: "
                            + ", ".join(f"<span style='color:{color}'>{n}</span> {c}"
                                        for n, c in top))
    return fig


def bought_figure(stax):
    return list_figure(stax, "bought")


def sold_figure(stax):
    return list_figure(stax, "sold")


def figures(stax):
    """The card's four blocks, (score, change, bought, sold)."""
    return aaii_votes.fold_hover_name(
        score_figure(stax), change_figure(stax), bought_figure(stax), sold_figure(stax))
