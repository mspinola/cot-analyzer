"""BofA's Global Fund Manager Survey, as the press reports it: a card on the sentiment page
(local `/sentiment`) and its published copy (sentiment.bluemagicai.com), under the AAII
allocation card. Added 2026-12-16 at the user's request; collected, with history back to
December 2019 and the growth, inflation and tail-risk blocks, 2026-12-21.

**Where the numbers come from.** The survey itself goes to BofA's research clients and
its panel, and BofA publishes no history. MaceNews writes up every survey the day it comes
out, in the same plain prose since December 2019. The live file is
`social/bofa_fms/fms.csv` in the marketdata store, which `scripts/collect_bofa_fms.py`
writes on the Windows producer from MaceNews's site, and the store's sync mirrors to the
Mac and the VPS. `bofa_fms.csv`, beside this file, is the history the same script read on
2026-12-21 (85 months); it seeds the store file and stands in for it wherever the store has
none, as in tests. Every cash, equity and crowded-trade figure the script read for December
2025 to December 2026 matched the ones typed in by hand before it, and every other month
was checked against the next month's article, which restates it; the few the script reads
wrong are corrected in its `CORRECTIONS`. March and October 2020 and January 2026 have no
article of their own and come from the next month's (their dates are blank). Panel size is
left out: the press reports disagree on it. A month an article does not state a number for
(February 2025's growth) is blank, and its bar is missing.

**Keeping it current.** The survey is published on a Tuesday near the middle of the month;
the Windows task `bofa fms` (`server-side/windows/bofa-fms.cmd`) runs the collector on
Tuesdays and Wednesdays and mirrors the store, and the nightly surveys publish does the
rest. A tie for the most crowded trade or the top tail risk is written "A; B", at the share
each got.

Six blocks, three across on a wide screen: what managers hold (average cash with BofA's
own trading-rule lines, the net share overweight global stocks, the most crowded trade) and
what they expect (net shares looking for stronger growth and for higher inflation, the top
tail risk). There is no percentile yet: seven years of months is short for ranking a
survey that BofA itself compares back to 2001.
"""
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components import aaii_votes
from components.plot_colors import hex_to_rgba

#: The history as read on 2026-12-21: the store file's seed, and its stand-in.
DATA = Path(__file__).resolve().parent / "bofa_fms.csv"
#: The live file, under the marketdata store.
STORE_FILE = Path("social") / "bofa_fms" / "fms.csv"
COLUMNS = ("month", "published", "survey_start", "survey_end", "cash", "equities", "growth",
           "inflation", "crowded", "crowded_pct", "tail_risk", "tail_risk_pct", "source")
#: BofA's cash rule as its June 2021 report prints it: buy global stocks with cash at or
#: above 5.0%, sell at or below 4.0%.
SELL_AT, BUY_AT = 4.0, 5.0
#: Months in the cash, stocks, growth and inflation blocks, and surveys in the crowded-trade
#: and tail-risk blocks.
MONTHS, CROWDED_MONTHS = 13, 6
HEIGHT = 230
COLOR = "#7fb2d9"

TITLE = "BofA Global Fund Manager Survey"
SUBTITLE = ("What big institutional investors worldwide say they hold each month (cash, "
            "stocks, the trade they find most crowded) and what they expect (growth, "
            "inflation, the risk they fear most).")
HOW_TO_READ = ("Cash is the average share of assets held in cash. BofA reads it as a "
               "contrarian signal: 4% or less is a sell signal for global stocks, 5% or "
               "more a buy. Stocks is the share of managers overweight global stocks minus "
               "the share underweight, so 51 means overweights lead by 51 points. Growth "
               "and inflation are the same kind of net share: those expecting a stronger "
               "world economy (or higher inflation) over the next year minus those "
               "expecting a weaker one (or lower), so -25 means pessimists lead by 25 "
               "points. The crowded trade and the tail risk are the answers the most "
               "managers gave; two names are a tie, each with the share shown. The numbers "
               "are read from MaceNews's write-up of each survey and start here in December "
               "2019.")
SOURCE = "BofA Global Fund Manager Survey (as reported by MaceNews)"


@dataclass(frozen=True)
class Fms:
    """`frame`: the last MONTHS surveys, oldest first, indexed by month start, with cash,
    equities, growth, inflation, crowded, crowded_pct, tail_risk and tail_risk_pct.
    `last`: the newest month."""
    frame: pd.DataFrame
    last: pd.Timestamp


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
    return Fms(frame=df.tail(MONTHS), last=df.index[-1])


def _months(index):
    """Axis labels: the month, with the year under each January and under the first month,
    unless January follows it, where the two years would collide on a phone."""
    return [f"{d:%b}<br>{d:%Y}" if d.month == 1 or (i == 0 and d.month != 12) else f"{d:%b}"
            for i, d in enumerate(index)]


def _finish(fig, title, index):
    fig.update_layout(
        height=HEIGHT, margin=dict(l=8, r=8, t=aaii_votes.BLOCK_TOP, b=34), bargap=0.25,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", showlegend=False,
        font=dict(color=vc.TEXT_COLOR, size=11), hovermode="closest",
        hoverlabel=dict(bgcolor="#0e1116", bordercolor=vc.GRID_COLOR,
                        font=dict(color=vc.HOVER_TEXT_COLOR)))
    fig.update_xaxes(tickmode="array", tickvals=list(range(len(index))),
                     ticktext=_months(index), tickangle=0, range=[-0.6, len(index) - 0.4],
                     showgrid=False, zeroline=False, fixedrange=True,
                     tickfont=dict(size=9, color=vc.TEXT_COLOR))
    fig.update_yaxes(showticklabels=False, showgrid=False, zeroline=False, fixedrange=True)
    fig.add_annotation(text=title, x=0, y=1, xref="paper", yref="paper", xanchor="left",
                       yanchor="bottom", align="left", showarrow=False,
                       font=dict(size=11, color=vc.TEXT_COLOR))
    return fig


def cash_figure(fms):
    """Average cash by month, against BofA's two rule lines."""
    cash = fms.frame["cash"]
    fig = go.Figure(go.Scatter(
        x=list(range(len(cash))), y=cash.to_numpy(), mode="lines+markers+text",
        line=dict(color=COLOR, width=2), marker=dict(color=COLOR, size=7),
        text=[f"{v:.1f}" for v in cash],
        # Just under the 4% line a label above its dot would sit on the line.
        textposition=["bottom center" if SELL_AT - 0.35 < v <= SELL_AT else "top center"
                      for v in cash], cliponaxis=False,
        textfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10),
        customdata=[f"{d:%b %Y}" for d in cash.index],
        hovertemplate="Average cash %{y:.1f}%<extra>%{customdata}</extra>"))
    _finish(fig, "Average cash, % of assets", cash.index)
    for level, label in ((SELL_AT, "Sell at 4% or less"), (BUY_AT, "Buy at 5% or more")):
        fig.add_hline(y=level, line=dict(color=vc.TEXT_COLOR, width=1, dash="dash"),
                      layer="below")
        fig.add_annotation(x=1, y=level, xref="paper", yref="y", xanchor="right",
                           yanchor="bottom", text=label, showarrow=False,
                           font=dict(size=9, color=vc.TEXT_COLOR))
    fig.update_yaxes(range=[min(2.9, float(cash.min()) - 0.3),
                            max(5.3, float(cash.max()) + 0.4)])
    return fig


def _net_bars(series, title, hover):
    """Signed net shares by month, each bar labelled; a month without a number has no bar."""
    have = series.notna()
    fig = go.Figure(go.Bar(
        x=list(range(len(series))), y=series.to_numpy(), marker=dict(color=hex_to_rgba(COLOR, 0.8)),
        text=[f"{v:.0f}" if ok else "" for v, ok in zip(series, have)], textposition="outside",
        cliponaxis=False, outsidetextfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10),
        textangle=0, customdata=[f"{d:%b %Y}" for d in series.index],
        hovertemplate=hover + "<extra>%{customdata}</extra>"))
    _finish(fig, title, series.index)
    fig.add_hline(y=0, line=dict(color=vc.TEXT_COLOR, width=1))
    low, high = float(series.min()), float(series.max())
    fig.update_yaxes(range=[min(0.0, low * 1.25) - (8 if low < 0 else 0),
                            max(10.0, high * 1.18)])
    return fig


def stocks_figure(fms):
    """Net share of managers overweight global stocks, by month."""
    return _net_bars(fms.frame["equities"], "Global stocks, net % overweight",
                     "Net %{y:.0f}% overweight global stocks")


def growth_figure(fms):
    """Net share of managers expecting a stronger world economy, by month."""
    return _net_bars(fms.frame["growth"], "Global growth, net % expecting stronger",
                     "Net %{y:.0f}% expect a stronger economy")


def inflation_figure(fms):
    """Net share of managers expecting higher inflation, by month."""
    return _net_bars(fms.frame["inflation"], "Global inflation, net % expecting higher",
                     "Net %{y:.0f}% expect higher inflation")


def _ranked_figure(fms, column, title):
    """The top answer to one question in the last surveys, newest on top, its name on its
    bar."""
    rows = fms.frame.iloc[::-1].head(CROWDED_MONTHS)
    labels = [f"{d:%b %Y}" for d in rows.index]
    names = ["" if pd.isna(n) else str(n).replace("; ", " / ") for n in rows[column]]
    share = rows[f"{column}_pct"].fillna(0)
    fig = go.Figure(go.Bar(
        x=share.to_numpy(), y=labels, orientation="h",
        marker=dict(color=hex_to_rgba(COLOR, 0.35)), customdata=names,
        hovertemplate="%{customdata}, %{x:.0f}% of managers<extra>%{y}</extra>"))
    aaii_votes._finish(fig, title, len(rows))
    fig.update_layout(height=HEIGHT)
    for row, name, v in zip(labels, names, share):
        fig.add_annotation(x=0, y=row, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f" {name} {v:.0f}%" if name else " not reported",
                           font=dict(size=11, color=vc.BRIGHTER_TEXT_COLOR))
    return fig


def crowded_figure(fms):
    """The most crowded trade of the last surveys."""
    return _ranked_figure(fms, "crowded", "Most crowded trade, % naming it")


def tail_figure(fms):
    """The biggest tail risk of the last surveys."""
    return _ranked_figure(fms, "tail_risk", "Biggest tail risk, % naming it")


def figures(fms):
    """The card's six blocks, (cash, stocks, crowded, growth, inflation, tail)."""
    return aaii_votes.fold_hover_name(
        cash_figure(fms), stocks_figure(fms), crowded_figure(fms), growth_figure(fms),
        inflation_figure(fms), tail_figure(fms))
