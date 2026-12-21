"""Helene Meisler's Saturday poll: a card on the sentiment page (local `/sentiment`) and its
published copy (sentiment.bluemagicai.com), under the Schwab card. Added 2026-12-21 at the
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
from her timeline on 2026-12-21, back to 2024-12-07: X serves her timeline and search no
further back, though she has run the poll since about 2019. 2026-09-26 had no poll and is
left out, not filled. It seeds the store file on the first
entry and stands in for it wherever the store has none, as in tests.

**Keeping it current.** The poll is posted around 7 AM New York time on Saturday and closes
a day later. Once it says "Final results", run `scripts/add_meisler_poll.py` (on the
Windows box, `meisler-week UP VOTES LINK` from the scheduler folder, a copy of
`server-side/windows/meisler-week.cmd`, which also mirrors the store and republishes the
page). The weekly consensus job reads the newest rows for its investor surveys tile.

Four blocks, two by two: the net spread (Up minus Down) of the last `RECENT_WEEKS` polls,
the newest poll as X shows it, every poll's Up share against SPY (total return, the page's
own weekly series), and what SPY did 1, 2 and 4 weeks after high and low readings against
every poll. That last one answers "is a high reading a warning?" from this file's own
history, recomputed on every render; with two years of polls it is a lean, not a rule.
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
#: Weeks after a poll in the outcomes block.
HORIZONS = (1, 2, 4)
#: The outcome rows: (label, test on the Up share). 65/35 is Meisler's own +/-30 spread;
#: 60/40 widens the net so the rows have enough polls to say something.
GROUPS = (("Every poll", lambda up: up >= 0),
          ("Up ≥ 65%", lambda up: up >= 65),
          ("Up ≥ 60%", lambda up: up >= 60),
          ("Up ≤ 40%", lambda up: up <= 40),
          ("Up ≤ 35%", lambda up: up <= 35))
PRICE_COLOR = "#c9d1d9"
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
               "not a sample. The lower left chart puts each week's Up share under SPY; "
               "the table beside it is what SPY did over the next 1, 2 and 4 weeks after "
               "high and low readings, against every poll, recomputed as weeks are added. "
               "The numbers are typed in from each poll's final result and start here in "
               "December 2024.")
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


def forward(poll, spy):
    """Per poll: SPY's return (percent) 1, 2 and 4 weeks on from the Friday close before
    it, NaN where those weeks have not happened. `spy` is weekly, keyed by Friday (the
    sentiment read's `frame["spy"]`). None when there is no SPY series."""
    if spy is None:
        return None
    spy = spy.dropna()
    if spy.empty:
        return None
    out = pd.DataFrame(index=poll.frame.index, columns=[f"w{h}" for h in HORIZONS], dtype=float)
    for d in poll.frame.index:
        base = d - pd.Timedelta(days=1)
        if base not in spy.index:
            continue
        i = spy.index.get_loc(base)
        for h in HORIZONS:
            if i + h < len(spy):
                out.loc[d, f"w{h}"] = (spy.iloc[i + h] / spy.iloc[i] - 1) * 100
    return out


def outcomes(poll, spy):
    """[(label, polls, {h: (mean %, share up %, polls with that horizon)})] for GROUPS,
    or None without SPY. A group with no polls is left out."""
    fwd = forward(poll, spy)
    if fwd is None:
        return None
    rows = []
    for label, test in GROUPS:
        hit = fwd[test(poll.frame["up"])]
        if hit.empty:
            continue
        cells = {}
        for h in HORIZONS:
            x = hit[f"w{h}"].dropna()
            cells[h] = (float(x.mean()), float((x > 0).mean() * 100), len(x)) if len(x) else None
        rows.append((label, len(hit), cells))
    return rows


def price_figure(poll, spy=None):
    """Every poll's Up share (bars, from 50) under SPY's line, the readings past 65 or
    under 35 marked. Without SPY the bars stand alone."""
    up = poll.frame["up"]
    below, total = rank(poll)
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=up.index, y=up - 50, base=50, yaxis="y",
        marker=dict(color=[hex_to_rgba(UP_COLOR if v >= 50 else DOWN_COLOR,
                                       0.9 if v >= 50 + WIDE / 2 or v <= 50 - WIDE / 2 else 0.4)
                           for v in up]),
        customdata=[f"{d:%b} {d.day}, {d:%Y}" for d in up.index],
        hovertemplate="Up %{y:.1f}%<extra>%{customdata}</extra>"))
    if spy is not None and not spy.dropna().empty:
        line = spy.dropna()
        line = line[line.index >= up.index[0] - pd.Timedelta(days=8)]
        fig.add_trace(go.Scatter(
            x=line.index, y=line.to_numpy(), mode="lines", yaxis="y2",
            line=dict(color=PRICE_COLOR, width=1.5),
            hovertemplate="SPY %{y:.2f}<extra>%{x|%b %d, %Y}</extra>"))
    bofa_card._finish(fig, f"Up share vs SPY: newest poll is {_ordinal(total - below + 1)} "
                           f"most bullish of {total}", up.index[:0])
    fig.update_xaxes(tickmode="auto", tickvals=None, ticktext=None, range=None,
                     tickformat="%b<br>%Y", dtick="M3")
    fig.update_layout(bargap=0.15, yaxis=dict(range=[0, 100], showticklabels=True, side="left",
                                              ticksuffix="%", tickvals=[35, 50, 65],
                                              tickfont=dict(size=9, color=vc.TEXT_COLOR)),
                      yaxis2=dict(overlaying="y", side="right", showgrid=False, zeroline=False,
                                  fixedrange=True, showticklabels=False))
    for y in (50 + WIDE / 2, 50 - WIDE / 2):
        fig.add_hline(y=y, line=dict(color=vc.TEXT_COLOR, width=1, dash="dot"))
    return fig


def outcomes_figure(poll, spy=None):
    """The outcomes table: per group, SPY's average return and how often it rose."""
    rows = outcomes(poll, spy)
    fig = go.Figure(go.Scatter(x=[None], y=[None], hoverinfo="skip"))
    bofa_card._finish(fig, "What SPY did after: average return, and how often it rose",
                      poll.frame.index[:0])
    fig.update_xaxes(range=[0, 1], showticklabels=False)
    if not rows:
        fig.update_yaxes(range=[3, -0.6])
        fig.add_annotation(x=0.02, y=0, xref="x", yref="y", xanchor="left", showarrow=False,
                           text="No SPY series on this page", font=dict(size=12, color=vc.TEXT_COLOR))
        return fig
    fig.update_yaxes(range=[len(rows) + 1.7, -0.6])
    # Two lines a cell (the return, then how often it rose) so a phone's width holds it.
    fig.update_layout(height=bofa_card.HEIGHT + 60)
    cols = (0.0, 0.40, 0.60, 0.80)
    heads = ["", *(f"{h} week{'s' if h > 1 else ''}" for h in HORIZONS)]
    for x, head in zip(cols, heads):
        fig.add_annotation(x=x, y=0, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=head, font=dict(size=10, color=vc.TEXT_COLOR))
    for r, (label, n, cells) in enumerate(rows, start=1):
        fig.add_annotation(x=cols[0], y=r, xref="x", yref="y", xanchor="left", showarrow=False,
                           text=f"{label} <span style='color:{vc.TEXT_COLOR}'>({n})</span>",
                           font=dict(size=11, color=vc.BRIGHTER_TEXT_COLOR))
        for x, h in zip(cols[1:], HORIZONS):
            c = cells[h]
            # Rounded first, so a -0.02 reads 0.0%, not -0.0%, and takes no colour.
            mean = None if c is None else round(c[0], 1) + 0.0
            text = ("n/a" if c is None else
                    f"{'0.0' if mean == 0 else f'{mean:+.1f}'}%<br>{c[1]:.0f}% up")
            color = (vc.TEXT_COLOR if c is None or mean == 0
                     else UP_COLOR if mean > 0 else DOWN_COLOR)
            fig.add_annotation(x=x, y=r, xref="x", yref="y", xanchor="left", showarrow=False,
                               text=text, font=dict(size=11, color=color))
    fig.add_annotation(x=0, y=len(rows) + 1.1, xref="x", yref="y", xanchor="left",
                       align="left", showarrow=False, font=dict(size=10, color=vc.TEXT_COLOR),
                       text=f"From the Friday close before each poll.<br>{len(poll.frame)} polls "
                            f"since {poll.frame.index[0]:%b %Y}: a lean, not a rule.")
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


def figures(poll, spy=None):
    """The card's four blocks, (recent, latest, price, after). `spy`: the sentiment read's
    weekly SPY, or None."""
    return (recent_figure(poll), latest_figure(poll), price_figure(poll, spy),
            outcomes_figure(poll, spy))

