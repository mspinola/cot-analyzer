"""BofA's Global Fund Manager Survey, as the press reports it: a card on the sentiment page
(local `/sentiment`) and its published copy (surveys.bluemagicai.com), under the AAII
allocation card. Added 2026-12-16 at the user's request.

**Where the numbers come from.** The survey itself goes to BofA's research clients and
its panel, and there is no free history. `bofa_fms.csv`, beside this file, holds the headline numbers
read from MaceNews's monthly write-ups, one row a month, each with its article. Every
cash and equity figure before the newest month was checked against a later article that
restates it. January 2026 comes only from February's article (no January one was found),
so its dates are blank. Panel size is left out: the press reports disagree on it.

**Keeping it current.** The survey is published on a Tuesday near the middle of the month.
Add a row, commit, and pull on the VPS; the nightly job does the rest. A tie for the most
crowded trade is written "A; B", at the share each got.

Three blocks: average cash with BofA's own trading-rule lines, the net share overweight
global stocks, and the most crowded trade of the last `CROWDED_MONTHS` surveys. There is no
percentile: a year of months is too short to rank against, unlike NAAIM's and AAII's.
"""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components import aaii_votes
from components.plot_colors import hex_to_rgba

DATA = Path(__file__).resolve().parent / "bofa_fms.csv"
#: BofA's cash rule as its June 2021 report prints it: buy global stocks with cash at or
#: above 5.0%, sell at or below 4.0%.
SELL_AT, BUY_AT = 4.0, 5.0
#: Months in the cash and stocks blocks, and surveys in the crowded-trade block.
MONTHS, CROWDED_MONTHS = 13, 6
HEIGHT = 230
COLOR = "#7fb2d9"

TITLE = "BofA Global Fund Manager Survey"
SUBTITLE = ("What big institutional investors worldwide say they hold each month: cash, "
            "stocks, and the trade they find most crowded.")
HOW_TO_READ = ("Cash is the average share of assets held in cash. BofA reads it as a "
               "contrarian signal: 4% or less is a sell signal for global stocks, 5% or "
               "more a buy. Stocks is the share of managers overweight global stocks minus "
               "the share underweight, so 51 means overweights lead by 51 points. The "
               "crowded trade is the one the most managers named; two names are a tie, "
               "each with the share shown. The numbers are typed in from press reports of "
               "the survey, which starts here in December 2025, too short a history for "
               "percentiles.")
SOURCE = "BofA Global Fund Manager Survey (as reported by MaceNews)"


@dataclass(frozen=True)
class Fms:
    """`frame`: the last MONTHS surveys, oldest first, indexed by month start, with cash,
    equities, crowded and crowded_pct. `last`: the newest month."""
    frame: pd.DataFrame
    last: pd.Timestamp


def read(path=DATA):
    """The card's numbers, or None when the file is missing or empty."""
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


def stocks_figure(fms):
    """Net share of managers overweight global stocks, by month."""
    net = fms.frame["equities"]
    fig = go.Figure(go.Bar(
        x=list(range(len(net))), y=net.to_numpy(), marker=dict(color=hex_to_rgba(COLOR, 0.8)),
        text=[f"{v:.0f}" for v in net], textposition="outside", cliponaxis=False,
        outsidetextfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10), textangle=0,
        customdata=[f"{d:%b %Y}" for d in net.index],
        hovertemplate="Net %{y:.0f}% overweight global stocks<extra>%{customdata}</extra>"))
    _finish(fig, "Global stocks, net % overweight", net.index)
    fig.add_hline(y=0, line=dict(color=vc.TEXT_COLOR, width=1))
    low = float(net.min())
    fig.update_yaxes(range=[min(0.0, low * 1.25), max(10.0, float(net.max()) * 1.18)])
    return fig


def crowded_figure(fms):
    """The most crowded trade of the last surveys, newest on top, its name on its bar."""
    rows = fms.frame.iloc[::-1].head(CROWDED_MONTHS)
    labels = [f"{d:%b %Y}" for d in rows.index]
    names = [str(n).replace("; ", " / ") for n in rows["crowded"]]
    share = rows["crowded_pct"]
    fig = go.Figure(go.Bar(
        x=share.to_numpy(), y=labels, orientation="h",
        marker=dict(color=hex_to_rgba(COLOR, 0.35)), customdata=names,
        hovertemplate="%{customdata}, %{x:.0f}% of managers<extra>%{y}</extra>"))
    aaii_votes._finish(fig, "Most crowded trade, % naming it", len(rows))
    fig.update_layout(height=HEIGHT)
    for row, name, v in zip(labels, names, share):
        fig.add_annotation(x=0, y=row, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f" {name} {v:.0f}%",
                           font=dict(size=11, color=vc.BRIGHTER_TEXT_COLOR))
    return fig


def figures(fms):
    """The card's three blocks, (cash, stocks, crowded)."""
    return cash_figure(fms), stocks_figure(fms), crowded_figure(fms)
