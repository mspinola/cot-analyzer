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

**The years before that** (added 2026-12-26) are in `meisler_poll_chart.csv`: 227 weeks,
2020-05-16 to 2024-11-30, read off the bar chart of net spread she posted on 2026-12-20
(the file's `source`) by `scripts/read_meisler_chart.py`. They are estimates, not typed
results: the chart gives the net spread only, so Up and Down are 50 plus and minus half of
it, and there are no vote counts. Scored against the 102 typed polls the same chart also
shows, the read is off by 0.17 net points on average and by more than 1 point once. Eleven
weeks in that stretch have no bar (no poll, or a net too near zero to draw) and are left
out. The dates are counted back in whole weeks from 2026-12-19. `read()` joins them ahead
of the typed rows and marks them `estimated`; they never enter the store file.

**Keeping it current.** The poll is posted around 7 AM New York time on Saturday and closes
a day later. Once it says "Final results", run `scripts/add_meisler_poll.py` (on the
Windows box, `meisler-week UP VOTES LINK` from the scheduler folder, a copy of
`server-side/windows/meisler-week.cmd`, which also mirrors the store and republishes the
page). The weekly consensus job reads the newest rows for its investor surveys tile.

**Was the majority right?** (added 2026-12-26.) Her question has an answer: from the
Friday close before the poll, the S&P 500 either closes 100 points higher before it closes
100 lower, or the reverse. `calls()` works that out per poll from the index's daily closes
(marketdata's `SPX`, the cash index in points; SPY cannot stand in, a 100-point test turns
on a few points) and the last two blocks draw it: the share of polls the majority got
right, and the index with each poll marked. Left out of the count: a 50/50 poll, a poll
the index has not settled yet, and a chart-read week within CLOSE_CALL of even, whose side
the read cannot vouch for. Checked against Neil Sethi's chart of 2026-12-12 (Dec 14, 2024
to Dec 5, 2026): 45 of 101 right, 19 of 52 in 2025, 25 of 46 in 2026, the same here. Two
things to keep beside any hit rate: the index went up first after 57% of polls, so always
answering Up beats the crowd's 52%, and 100 points was 3.4% of the index in 2020 and 1.4%
in 2026. Without `SPX` in the store the card draws its first four blocks only.

Four blocks, two by two, and the two above under them: the net spread (Up minus Down) of the last `RECENT_WEEKS` polls,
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
from components import aaii_votes, bofa_card, sentiment
from components.plot_colors import hex_to_rgba

#: The history as read on 2026-12-21: the store file's seed, and its stand-in.
DATA = Path(__file__).resolve().parent / "meisler_poll.csv"
#: The earlier weeks, read off her chart of 2026-12-20: estimates, joined ahead of DATA.
CHART = Path(__file__).resolve().parent / "meisler_poll_chart.csv"
#: The live file, under the marketdata store.
STORE_FILE = Path("social") / "meisler_poll" / "polls.csv"
COLUMNS = ("date", "up", "down", "votes", "source")
#: The S&P 500 cash index in marketdata, daily, in index points.
INDEX = "SPX"
#: Her question: which comes first, this many points up or down?
POINTS = 100.0
#: A chart-read net spread nearer to even than this is not given a side (98% of the
#: chart's reads are within 1 point of the typed result).
CLOSE_CALL = 1.0
#: The card's blocks: the first four always, the last two with the index.
BLOCKS = ("recent", "latest", "price", "after")
SCORED_BLOCKS = ("right", "calls")
#: The blocks drawn across the whole card rather than in half of it: six and a half
#: years of weekly bars, and two years of dots on the index, are cramped at half width.
WIDE_BLOCKS = ("price", "calls")
#: A wide block's height on the published page off a phone, in px. At its own height
#: (230 or 290) a chart drawn across the whole card is long and low.
WIDE_HEIGHT = 380
#: Polls on the marked index chart: about two years.
CALLS_WEEKS = 104
MUTED_COLOR = "#8b949e"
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
               "From December 2024 the numbers are typed in from each poll's final "
               "result. Earlier weeks, back to May 2020, are read off a chart of the net "
               "spread she posted in December 2026: good to about half a point, with no "
               "vote counts, and left of the dotted upright line in the lower chart. "
               "The last two blocks score the crowd: from the Friday close before each "
               "poll, did the S&P 500 close 100 points the majority's way before it closed "
               "100 the other way? Read the hit rate beside what always answering Up "
               "would have scored, since the index has mostly risen, and note that 100 "
               "points is a smaller move now than in 2020.")
SOURCE = "Helene Meisler's Saturday poll (x.com/Chartfest1)"


@dataclass(frozen=True)
class Poll:
    """`frame`: every poll, oldest first, indexed by its Saturday, with up, down, votes,
    source, net (up minus down) and estimated (True for a week read off her chart, which
    has no votes). `last`: the newest Saturday. `index`: the S&P 500's daily closes, or
    None when the store has none (the scored blocks are then left out)."""
    frame: pd.DataFrame
    last: pd.Timestamp
    index: pd.Series | None = None


def store_path(store=None):
    """The live file under `store` (default $MARKETDATA_STORE), or None without a store."""
    store = store or os.environ.get("MARKETDATA_STORE")
    return Path(store).expanduser() / STORE_FILE if store else None


def source_path(store=None):
    """The file to read: the store's when it has one, else the seed beside this file."""
    live = store_path(store)
    return live if live is not None and live.is_file() else DATA


def read(path=None, store=None, chart=None, index=None, get_bars=None):
    """The card's numbers, or None when the file is missing or empty. With no `path` the
    typed polls come from `source_path(store)`, the weeks before them from CHART and the
    S&P 500's closes from marketdata (`get_bars`, default the store's); a `path` is read
    alone unless `chart` names a file of earlier weeks to join, and scored only against
    an `index` that is passed."""
    if path is None and index is None:
        index = sentiment._close(get_bars or sentiment._get_bars, INDEX)
    if path is None and chart is None:
        chart = CHART
    path = path or source_path(store)
    if not Path(path).exists():
        return None
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    if df.empty:
        return None
    df["estimated"] = False
    if chart is not None and Path(chart).exists():
        old = pd.read_csv(chart, parse_dates=["date"]).set_index("date").sort_index()
        old = old[old.index < df.index[0]]
        old["estimated"] = True
        df = pd.concat([old, df])
    df["net"] = df["up"] - df["down"]
    return Poll(frame=df, last=df.index[-1], index=index)


def blocks(poll):
    """The names of the blocks `figures(poll)` draws, in its order."""
    return BLOCKS + (SCORED_BLOCKS if hit_rates(poll) is not None else ())


def calls(poll):
    """Per poll, how her question came out, or None without the index. `base`: the S&P
    500's last close before the poll. `first`: "up" or "down", whichever POINTS from
    `base` the index closed beyond first, None while neither has happened. `days`:
    sessions it took. `right`: whether the majority named `first`; None for a 50/50
    poll, an unsettled one, and a chart-read week within CLOSE_CALL of even."""
    if poll.index is None:
        return None
    closes = poll.index.dropna().sort_index()
    values, dates = closes.to_numpy(), closes.index
    rows = []
    for day, net, estimated in zip(poll.frame.index, poll.frame["net"], poll.frame["estimated"]):
        i = dates.searchsorted(day) - 1
        if i < 0:
            rows.append((float("nan"), None, None, None))
            continue
        after = values[i + 1:]
        ups, downs = (after >= values[i] + POINTS).nonzero()[0], (after <= values[i] - POINTS).nonzero()[0]
        up_at = ups[0] if len(ups) else len(after)
        down_at = downs[0] if len(downs) else len(after)
        first = None if up_at == down_at else "up" if up_at < down_at else "down"
        called = abs(net) >= (CLOSE_CALL if estimated else 1e-9)
        rows.append((float(values[i]), first, min(up_at, down_at) + 1 if first else None,
                     (first == ("up" if net > 0 else "down")) if first and called else None))
    return pd.DataFrame(rows, index=poll.frame.index, columns=["base", "first", "days", "right"])


def hit_rates(poll):
    """[(label, polls right, polls decided)] for the right block, and the share of
    decided polls after which the index went up first; None without the index. A group
    with no decided poll is left out."""
    scored = calls(poll)
    if scored is None:
        return None
    decided = scored[scored["right"].notna()]
    if decided.empty:
        return None
    net = poll.frame["net"].reindex(decided.index)
    groups = (("Every decided poll", decided),
              ("Majority said Up", decided[net > 0]),
              ("Majority said Down", decided[net < 0]),
              (f"Spread past {WIDE:.0f}", decided[net.abs() >= WIDE]),
              ("Last 52 polls", decided.tail(52)),
              ("Last 13 polls", decided.tail(13)))
    rows = [(label, int(g["right"].sum()), len(g)) for label, g in groups if len(g)]
    return rows, float((decided["first"] == "up").mean() * 100)


def typed_from(poll):
    """The Saturday of the first typed poll, or None when no week is read off the chart."""
    est = poll.frame["estimated"]
    return poll.frame.index[~est][0] if est.any() and not est.all() else None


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
        customdata=[[f"{d:%b} {d.day}, {d:%Y}", "<br>read off her chart" if e else ""]
                    for d, e in zip(up.index, poll.frame["estimated"])],
        hovertemplate="Up %{y:.1f}%%{customdata[1]}<extra>%{customdata[0]}</extra>"))
    if spy is not None and not spy.dropna().empty:
        line = spy.dropna()
        line = line[line.index >= up.index[0] - pd.Timedelta(days=8)]
        fig.add_trace(go.Scatter(
            x=line.index, y=line.to_numpy(), mode="lines", yaxis="y2",
            line=dict(color=PRICE_COLOR, width=1.5),
            hovertemplate="SPY %{y:.2f}<extra>%{x|%b %d, %Y}</extra>"))
    bofa_card._finish(fig, f"Up share vs SPY: newest is {_ordinal(total - below + 1)} "
                           f"highest of {total}", up.index[:0])
    long = (up.index[-1] - up.index[0]).days > 3 * 366
    fig.update_xaxes(tickmode="auto", tickvals=None, ticktext=None, range=None,
                     **(dict(tickformat="%Y", dtick="M12") if long
                        else dict(tickformat="%b<br>%Y", dtick="M3")))
    fig.update_layout(bargap=0.15, yaxis=dict(range=[0, 100], showticklabels=True, side="left",
                                              ticksuffix="%", tickvals=[35, 50, 65],
                                              tickfont=dict(size=9, color=vc.TEXT_COLOR)),
                      yaxis2=dict(overlaying="y", side="right", showgrid=False, zeroline=False,
                                  fixedrange=True, showticklabels=False))
    for y in (50 + WIDE / 2, 50 - WIDE / 2):
        fig.add_hline(y=y, line=dict(color=vc.TEXT_COLOR, width=1, dash="dot"))
    first = typed_from(poll)
    if first is not None:
        # Left of this line the bars are read off her chart, right of it typed from X.
        edge = first - pd.Timedelta(days=3.5)
        fig.add_shape(type="line", x0=edge, x1=edge, y0=0, y1=100, xref="x", yref="y",
                      line=dict(color=vc.TEXT_COLOR, width=1, dash="dot"))
        fig.add_annotation(x=edge, y=3, xref="x", yref="y", xanchor="right", xshift=-4,
                           showarrow=False, text="read off her chart",
                           font=dict(size=9, color=vc.TEXT_COLOR))
    return fig


def outcomes_figure(poll, spy=None):
    """The outcomes table: per group, SPY's average return and how often it rose."""
    rows = outcomes(poll, spy)
    fig = go.Figure(go.Scatter(x=[None], y=[None], hoverinfo="skip"))
    bofa_card._finish(fig, "What SPY did next: average return, share up",
                      poll.frame.index[:0])
    fig.update_xaxes(range=[0, 1], showticklabels=False)
    if not rows:
        fig.update_yaxes(range=[3, -0.6])
        fig.add_annotation(x=0.02, y=0, xref="x", yref="y", xanchor="left", showarrow=False,
                           text="No SPY series on this page", font=dict(size=12, color=vc.TEXT_COLOR))
        return fig
    fig.update_yaxes(range=[len(rows) + 2.0, -0.6])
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
    fig.add_annotation(x=0, y=len(rows) + 1.25, xref="x", yref="y", xanchor="left",
                       align="left", showarrow=False, font=dict(size=10, color=vc.TEXT_COLOR),
                       text=f"From the Friday close before each poll.<br>{len(poll.frame)} polls "
                            f"since {poll.frame.index[0]:%b %Y}{_estimated_note(poll)}.<br>"
                            "A lean, not a rule.")
    return fig


def right_figure(poll):
    """How often the majority named the side the S&P 500 reached first, by group, against
    a coin flip."""
    rows, up_first = hit_rates(poll)
    share = [100 * r / n for _, r, n in rows]
    fig = go.Figure(go.Bar(
        y=[r + 0.16 for r in range(len(rows))], x=share, orientation="h", width=0.36,
        marker=dict(color=[hex_to_rgba(UP_COLOR if v > 50 else DOWN_COLOR if v < 50
                                       else MUTED_COLOR, 0.8) for v in share]),
        customdata=[[label, r, n] for label, r, n in rows],
        hovertemplate="%{x:.0f}% right (%{customdata[1]} of %{customdata[2]})"
                      "<extra>%{customdata[0]}</extra>"))
    bofa_card._finish(fig, "Was the majority right? Share of polls", poll.frame.index[:0])
    fig.update_layout(height=bofa_card.HEIGHT + 60)
    # Past 100 so a long bar's figures still fit beside it at a phone's width. Each
    # group's name sits over its bar: inside one it ran into the figures on a short bar.
    fig.update_xaxes(range=[0, 135], showticklabels=False)
    fig.update_yaxes(range=[len(rows) + 1.0, -0.75])
    fig.add_shape(type="line", x0=50, x1=50, y0=-0.5, y1=len(rows) - 0.45, xref="x", yref="y",
                  line=dict(color=vc.TEXT_COLOR, width=1, dash="dot"))
    fig.add_annotation(x=50, y=-0.6, xref="x", yref="y", xanchor="left", xshift=3,
                       showarrow=False, text="coin flip",
                       font=dict(size=9, color=vc.TEXT_COLOR))
    for row, ((label, r, n), v) in enumerate(zip(rows, share)):
        fig.add_annotation(x=0, y=row - 0.3, xref="x", yref="y", xanchor="left",
                           showarrow=False, text=label,
                           font=dict(size=10, color=vc.TEXT_COLOR))
        fig.add_annotation(x=max(v, 50) + 1.5, y=row + 0.16, xref="x", yref="y", xanchor="left",
                           showarrow=False, text=f"{v:.0f}% <span style='color:{vc.TEXT_COLOR}'>"
                                                 f"({r} of {n})</span>",
                           font=dict(size=11, color=vc.BRIGHTER_TEXT_COLOR))
    fig.add_annotation(x=0, y=len(rows) + 0.35, xref="x", yref="y", xanchor="left", align="left",
                       showarrow=False, font=dict(size=10, color=vc.TEXT_COLOR),
                       text=f"Always answering Up would have scored {up_first:.0f}%.<br>"
                            "Ties and polls still open are left out.")
    return fig


def calls_figure(poll):
    """The S&P 500 over the last CALLS_WEEKS polls, each poll a dot at the Friday close
    it started from: green where the majority was right, red where wrong, grey where
    there is no verdict."""
    scored = calls(poll).tail(CALLS_WEEKS)
    scored = scored[scored["base"].notna()]
    frame = poll.frame.reindex(scored.index)
    line = poll.index[poll.index.index >= scored.index[0] - pd.Timedelta(days=8)]
    fig = go.Figure(go.Scatter(x=line.index, y=line.to_numpy(), mode="lines",
                               line=dict(color=PRICE_COLOR, width=1.2), hoverinfo="skip"))
    said = ["Up" if n > 0 else "Down" if n < 0 else "Even" for n in frame["net"]]
    came = [("no 100-point close yet" if f is None else
             f"{f} 100 first, in {int(d)} session{'s' if d > 1 else ''}")
            for f, d in zip(scored["first"], scored["days"])]
    verdict = ["no verdict" if r is None else "right" if r else "wrong" for r in scored["right"]]
    fig.add_trace(go.Scatter(
        x=scored.index - pd.Timedelta(days=1), y=scored["base"].to_numpy(), mode="markers",
        marker=dict(size=6, line=dict(width=0),
                    color=[MUTED_COLOR if r is None else UP_COLOR if r else DOWN_COLOR
                           for r in scored["right"]]),
        customdata=[[f"{d:%b} {d.day}, {d:%Y}", s, u, c, v] for d, s, u, c, v
                    in zip(scored.index, said, frame["up"], came, verdict)],
        hovertemplate=("Majority said %{customdata[1]} (Up %{customdata[2]:.1f}%)<br>"
                       "S&P 500 %{y:,.0f}: %{customdata[3]}<br>Majority %{customdata[4]}"
                       "<extra>%{customdata[0]}</extra>")))
    bofa_card._finish(fig, "S&P 500, each poll: majority right or wrong", poll.frame.index[:0])
    fig.update_layout(height=bofa_card.HEIGHT + 60)
    fig.update_xaxes(tickmode="auto", tickvals=None, ticktext=None, range=None,
                     tickformat="%b<br>%Y", dtick="M6")
    fig.update_yaxes(showticklabels=True, side="left", tickformat=",.0f", nticks=5,
                     tickfont=dict(size=9, color=vc.TEXT_COLOR))
    fig.add_annotation(x=0, y=0, xref="paper", yref="paper", xanchor="left", yanchor="bottom",
                       showarrow=False, font=dict(size=10, color=vc.TEXT_COLOR),
                       text=(f"<span style='color:{UP_COLOR}'>●</span> right  "
                             f"<span style='color:{DOWN_COLOR}'>●</span> wrong  "
                             f"<span style='color:{MUTED_COLOR}'>●</span> no verdict"))
    return fig


def _estimated_note(poll):
    n = int(poll.frame["estimated"].sum())
    return f", {n} read off her chart" if n else ""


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
    """The card's blocks, in `blocks(poll)`'s order: (recent, latest, price, after), then
    (right, calls) when the poll carries the S&P 500 and any poll has a verdict. `spy`:
    the sentiment read's weekly SPY, or None."""
    figs = (recent_figure(poll), latest_figure(poll), price_figure(poll, spy),
            outcomes_figure(poll, spy))
    if hit_rates(poll) is None:
        return aaii_votes.fold_hover_name(*figs)
    return aaii_votes.fold_hover_name(*figs, right_figure(poll), calls_figure(poll))

