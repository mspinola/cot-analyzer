"""Helene Meisler's Saturday poll: a card on the sentiment page (local `/sentiment`) and its
published copy (surveys.bluemagicai.com), under the Schwab card. Added 2026-12-21 at the
user's request.

**What it is.** Every Saturday morning Helene Meisler (@Chartfest1 on X), a sentiment
technician, asks her followers one question: "The next 100 points for the S&P?", Up or
Down. One to four thousand traders answer over the day. She reads the spread between the
two as a contrarian gauge: a net spread past 30 either way is rare, and she says the
bullish ones have mostly come after an extended run. It is a quick traders' read beside
AAII's individual investors and NAAIM's managers, never counted in the consensus score.

**Where the numbers come from.** The poll itself, on X: the Up and Down shares as X prints
them once the poll closes ("Final results"), the vote count, and the post's link, one row a
Saturday. The live file is `social/meisler_poll/polls.csv` in the marketdata store, which
the Windows producer writes and mirrors to the Mac and the VPS, the same road AAII's and
NAAIM's hand-typed weeks take. `meisler_poll.csv`, beside this file, is the history read
from her timeline on 2026-12-21 (back to December 2024; 2026-09-26 and 2026-10-03 had no
poll in the search and are left out, not filled). It seeds the store file on the first
entry and stands in for it wherever the store has none, as in tests.

**Keeping it current.** The poll is posted around 7 AM New York time on Saturday and closes
a day later. Once it says "Final results", run `scripts/add_meisler_poll.py` (on the
Windows box, `meisler-week UP VOTES LINK` from the scheduler folder, a copy of
`server-side/windows/meisler-week.cmd`, which also mirrors the store and republishes the
page). The weekly consensus job reads the newest rows for its investor surveys tile.

Three blocks: the net spread (Up minus Down) of the last `RECENT_WEEKS` polls, the whole
history with its rank, and the newest poll as X shows it.
"""
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components import bofa_card
from components.plot_colors import hex_to_rgba

#: The history as read on 2026-12-21: the store file's seed, and its stand-in.
DATA = Path(__file__).resolve().parent / "meisler_poll.csv"
#: The live file, under the marketdata store.
STORE_FILE = Path("social") / "meisler_poll" / "polls.csv"
COLUMNS = ("date", "up", "down", "votes", "source")
#: Polls in the recent block.
RECENT_WEEKS = 13
#: The net spread Meisler calls wide (her post of 2026-12-20: "only the 9th time the net +
#: spread is over 30" in seven years of the poll).
WIDE = 30.0
UP_COLOR, DOWN_COLOR = "#6cc28f", "#d9776b"

TITLE = "Helene Meisler's Saturday poll"
SUBTITLE = ("What traders on X expect from the S&P 500 each weekend: is the next 100-point "
            "move up or down?")
HOW_TO_READ = ("Every Saturday the sentiment technician Helene Meisler (@Chartfest1) asks "
               "her followers whether the S&P 500's next 100 points are up or down. The "
               "net spread is the Up share minus the Down share, so 65.8% Up is +31.6. "
               "She reads it against the crowd: a spread past 30 either way (the dashed "
               "lines) is rare, and she notes that the wide bullish ones have mostly come "
               "after an extended run rather than near a low. One to four thousand people "
               "vote, self-selected from her followers, so it is a traders' mood read, "
               "not a sample. The numbers are typed in from each poll's final result and "
               "start here in December 2024.")
SOURCE = "Helene Meisler's Saturday poll (x.com/Chartfest1)"


@dataclass(frozen=True)
class Poll:
    """`frame`: every poll, oldest first, indexed by its Saturday, with up, down, votes,
    source and net (up minus down). `last`: the newest Saturday."""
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
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    if df.empty:
        return None
    df["net"] = df["up"] - df["down"]
    return Poll(frame=df, last=df.index[-1])


def rank(poll):
    """(polls at or below the newest net spread, polls in all): how bullish the newest poll
    is against every one in the file."""
    net = poll.frame["net"]
    return int((net <= net.iloc[-1]).sum()), len(net)


def _colors(net, strong=0.85, weak=0.45):
    return [hex_to_rgba(UP_COLOR if v >= 0 else DOWN_COLOR, strong if abs(v) >= WIDE else weak)
            for v in net]


def _wide_lines(fig):
    fig.add_hline(y=0, line=dict(color=vc.TEXT_COLOR, width=1))
    for y in (WIDE, -WIDE):
        fig.add_hline(y=y, line=dict(color=vc.TEXT_COLOR, width=1, dash="dot"))


def _range(net):
    top = max(WIDE, float(net.abs().max())) * 1.3
    return [-top, top]


def recent_figure(poll):
    """The net spread of the last RECENT_WEEKS polls, each labelled."""
    net = poll.frame["net"].tail(RECENT_WEEKS)
    fig = go.Figure(go.Bar(
        x=list(range(len(net))), y=net.to_numpy(), marker=dict(color=_colors(net)),
        text=[f"{v:+.0f}" for v in net], textposition="outside", cliponaxis=False,
        outsidetextfont=dict(color=vc.BRIGHTER_TEXT_COLOR, size=10), textangle=0,
        customdata=[[f"{d:%b} {d.day}, {d:%Y}", u, v] for d, u, v
                    in zip(net.index, poll.frame["up"].tail(RECENT_WEEKS),
                           poll.frame["votes"].tail(RECENT_WEEKS))],
        hovertemplate=("Net %{y:+.1f} (Up %{customdata[1]:.1f}%)<br>%{customdata[2]:,} votes"
                       "<extra>%{customdata[0]}</extra>")))
    bofa_card._finish(fig, f"Net spread, last {len(net)} polls (Up minus Down)", net.index)
    fig.update_xaxes(ticktext=[f"{d:%b}<br>{d.day}" for d in net.index])
    _wide_lines(fig)
    fig.update_yaxes(range=_range(net))
    return fig


def history_figure(poll):
    """Every poll's net spread. Only the high, the low and the newest carry their number."""
    net = poll.frame["net"]
    named = {int(net.argmax()), int(net.argmin()), len(net) - 1}
    fig = go.Figure(go.Bar(
        x=list(range(len(net))), y=net.to_numpy(), marker=dict(color=_colors(net)),
        customdata=[f"{d:%b} {d.day}, {d:%Y}" for d in net.index],
        hovertemplate="Net %{y:+.1f}<extra>%{customdata}</extra>"))
    below, total = rank(poll)
    bofa_card._finish(fig, f"Every poll since {net.index[0]:%b %Y}: newest is "
                           f"{_ordinal(total - below + 1)} most bullish of {total}", net.index)
    # Bars this narrow drop outside text, so the named ones are annotations.
    for i in sorted(named):
        v = float(net.iloc[i])
        fig.add_annotation(x=i, y=v, xref="x", yref="y", text=f"{v:+.0f}", showarrow=False,
                           yanchor="bottom" if v >= 0 else "top",
                           font=dict(size=10, color=vc.BRIGHTER_TEXT_COLOR))
    # A tick at each quarter's first poll, with the year at January and at the start; the
    # start's tick is dropped when a quarter's comes within six polls, or the two collide.
    ticks = [i for i, d in enumerate(net.index)
             if i and d.month in (1, 4, 7, 10) and net.index[i - 1].month != d.month]
    if not ticks or ticks[0] > 6:
        ticks.insert(0, 0)
    fig.update_xaxes(tickvals=ticks, ticktext=[
        f"{net.index[i]:%b}<br>{net.index[i]:%Y}" if i == ticks[0] or net.index[i].month == 1
        else f"{net.index[i]:%b}" for i in ticks])
    fig.update_layout(bargap=0.1)
    _wide_lines(fig)
    fig.update_yaxes(range=_range(net))
    return fig


def latest_figure(poll):
    """The newest poll as X shows it: two bars, Up and Down, with their shares."""
    new = poll.frame.iloc[-1]
    fig = go.Figure(go.Bar(
        y=[0, 1], x=[new["up"], new["down"]], orientation="h", width=0.55,
        marker=dict(color=[hex_to_rgba(UP_COLOR, 0.85), hex_to_rgba(DOWN_COLOR, 0.85)]),
        hovertemplate="%{x:.1f}%<extra></extra>"))
    bofa_card._finish(fig, f"Newest poll, {poll.last:%b} {poll.last.day}, {poll.last:%Y}",
                      poll.frame.index[:0])
    fig.update_xaxes(range=[0, 100], showticklabels=False)
    fig.update_yaxes(range=[2.1, -0.6])
    for row, label, share in ((0, "Up", new["up"]), (1, "Down", new["down"])):
        fig.add_annotation(x=1.5, y=row, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f"<b>{label}</b>", font=dict(size=13, color="#0e1116"))
        fig.add_annotation(x=share + 1.5, y=row, xref="x", yref="y", xanchor="left",
                           showarrow=False, text=f"{share:.1f}%",
                           font=dict(size=13, color=vc.BRIGHTER_TEXT_COLOR))
    fig.add_annotation(x=0, y=1.85, xref="x", yref="y", xanchor="left", showarrow=False,
                       text=f"Net {new['net']:+.1f} · {int(new['votes']):,} votes",
                       font=dict(size=12, color=vc.TEXT_COLOR))
    return fig


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def figures(poll):
    """The card's three blocks, (recent, history, latest)."""
    return recent_figure(poll), history_figure(poll), latest_figure(poll)

