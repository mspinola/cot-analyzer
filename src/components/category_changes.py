"""Change in each category's longs, shorts and spreads between two reports.

The rest of the Categories page draws net positions through time. A net line cannot
say whether a category got less long by selling longs or by adding shorts, and it
cannot say how much of a move in open interest was spreading. This panel is one
interval, taken apart: one group of three bars per category, on one axis.

The three bars are the three things the report prints for a category, each drawn
once. Long and short are its outright legs, which the CFTC prints with spreading
already taken out. Spreading is the third: one trader long one month and short
another, so it belongs to neither side, and drawing it under both (as a long panel
and a short panel had to) printed every spread figure twice. The bars are coloured
by which leg they are, the same in every group, so long against short reads across
the whole panel; the category's own colour is on its name.

It is an accounting identity, which is what makes the panel checkable. The long
bars sum to the change in open interest excluding spreads, and so do the short bars,
since every outright long is someone's outright short. The spread bars sum to the
change in spreading, and the two sums together are the change in open interest, to
the contract (the reports print the non-reportable leg as the residual). The group
left of the divider is those sums.

Store-free: it reads a frame `cotmetrics.categories` already built and never touches
the indexer.
"""

from collections import namedtuple

import cotmetrics.categories as categories
import cotmetrics.constants as const
import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components.plot_colors import hex_to_rgba
from components.plot_traces import format_net

# The intervals offered, in weekly reports. A quarter and a year are how the report
# is usually read; four weeks is a month of reports.
INTERVAL_CHOICES = (1, 4, 13, 26, 52)
DEFAULT_INTERVAL = 1
# How many report dates the "week ending" control lists, newest first.
END_DATE_CHOICES = 156

# The total column. Every mark on this panel is a change, and this label says so: a
# bare "Open Interest" reads as a level.
OPEN_INTEREST_LABEL = "\u0394 Open Interest"
# The three legs, named once for the legend, the hovers and the tests.
LONG_NAME = "Long"
SHORT_NAME = "Short"
SPREAD_NAME = "Spreads"
# Coloured by leg, not by category. The app's diverging pair, teal and orange, in
# place of the green and red a trading chart reaches for: that is the worst pair for
# the commonest colour-vision deficiency (see the note at CATEGORY_DIVERGING_UP).
# The spread bar is neutral and hatched: it is not a side.
LONG_COLOR = vc.CATEGORY_DIVERGING_UP
SHORT_COLOR = vc.CATEGORY_DIVERGING_DOWN
SPREAD_COLOR = vc.TEXT_COLOR
SPREAD_ALPHA = 0.45
SPREAD_PATTERN = "/"
# Short on purpose: it is one interval above a page of history, and the bars only
# need to be compared with each other.
PANEL_HEIGHT = 350
# What the line under each group name is.
NET_PREFIX = "net"
TOTAL_PREFIX = "total"

# `long` and `short` are the outright legs; `spread` is None for a category the
# report prints no spreading for (producers, non-reportables), which is not zero.
Change = namedtuple("Change", "label long short spread color summary")
Interval = namedtuple("Interval", "start end weeks rows")


def report_dates(df):
    """The report date of each row, as timestamps.

    The frame is indexed by the date the price join landed on, and carries the
    report's own date as a column; the interval is labelled with the report's.
    """
    if const.REPORT_DATE_XLS in df.columns:
        return pd.to_datetime(df[const.REPORT_DATE_XLS]).reset_index(drop=True)
    return pd.Series(pd.to_datetime(df.index))


def end_date_options(df, limit=END_DATE_CHOICES):
    """Dropdown options for the interval's last report, newest first."""
    dates = report_dates(df).dropna().iloc[::-1].iloc[:limit]
    return [{"label": d.strftime("%Y-%m-%d"), "value": d.strftime("%Y-%m-%d")}
            for d in dates]


def interval_changes(df, series, weeks=DEFAULT_INTERVAL, end=None):
    """The columns for one interval: an `Interval` and its list of `Change`.

    `weeks` counts reports, not calendar weeks, so an interval that crosses a lapse in
    publication still spans that many reports; the start and end dates on the
    `Interval` say what it actually covered. `end` is a report date (anything
    `pd.Timestamp` reads), defaulting to the latest; a date between two reports
    resolves to the one before it. None when the frame cannot span the interval.

    Every category in `series` contributes, whatever the page's checklist says: with
    one left out the bars stop adding up to the change in open interest, and adding
    up is the point. The first row is that total, split the same way.
    """
    if df is None or df.empty or const.OPEN_INTEREST not in df.columns:
        return None
    dates = report_dates(df)
    last = len(df) - 1
    if end is not None:
        at_or_before = dates[dates <= pd.Timestamp(end)]
        if at_or_before.empty:
            return None
        last = at_or_before.index[-1]
    first = last - int(weeks)
    if first < 0:
        return None

    def delta(column):
        if column not in df.columns:
            return None
        a, b = df[column].iloc[first], df[column].iloc[last]
        return None if pd.isna(a) or pd.isna(b) else float(b - a)

    rows, spread_total = [], 0.0
    for s in series:
        longs = delta(categories.long_col(s.spec))
        shorts = delta(categories.short_col(s.spec))
        if longs is None or shorts is None:
            continue
        spread = delta(categories.spread_col(s.spec))
        spread_total += spread or 0.0
        rows.append(Change(s.label, longs, shorts, spread, s.color, False))
    d_oi = delta(const.OPEN_INTEREST)
    if d_oi is None or not rows:
        return None
    outright = d_oi - spread_total
    total = Change(OPEN_INTEREST_LABEL, outright, outright, spread_total, None, True)
    return Interval(dates.iloc[first], dates.iloc[last], int(weeks), [total] + rows)


def side_total(row, side):
    """A row's whole change on one side: its outright leg plus its spreading."""
    return getattr(row, side) + (row.spread or 0.0)


def net_changes(interval):
    """(label, change in net, colour) per category: longs added minus shorts added.

    Spreading is on both sides, so it cancels and the outright legs are the net.
    """
    return [(r.label, r.long - r.short, r.color) for r in interval.rows
            if not r.summary]


def _signed(value):
    """Accounting style, with an explicit plus so a rise reads as one at a glance."""
    text = format_net(round(value))
    return text if value <= 0 else "+" + text


def _tick_text(row, palette):
    """A group's name on the axis, in its category's colour, with its bottom line.

    Under each category is the change in its net position, long minus short, which is
    the one number a reader would otherwise work out from the two bars above it.
    Spreading is on both sides of a book and cancels, so it does not enter. The total
    group nets to nothing by construction (every outright long is someone's short),
    so it carries the change in open interest instead, which is what it is the
    total of.
    """
    color = palette[4] if row.summary else row.color
    if row.summary:
        line = f"{TOTAL_PREFIX} {_signed(row.long + (row.spread or 0.0))}"
    else:
        line = f"{NET_PREFIX} {_signed(row.long - row.short)}"
    return f'<span style="color:{color}">{row.label}<br><b>{line}</b></span>'


def build_changes_figure(interval, palette, title=None):
    """One panel of grouped bars: long, short and spreads for every category."""
    rows = interval.rows
    positions = list(range(len(rows)))
    legs = (
        (LONG_NAME, [r.long for r in rows], LONG_COLOR, None),
        (SHORT_NAME, [r.short for r in rows], SHORT_COLOR, None),
        (SPREAD_NAME, [r.spread for r in rows],
         hex_to_rgba(SPREAD_COLOR, SPREAD_ALPHA), SPREAD_PATTERN),
    )
    fig = go.Figure()
    for name, values, color, pattern in legs:
        marker = dict(color=color, line=dict(color=color, width=0.5))
        if pattern:
            marker["pattern"] = dict(shape=pattern, size=6, solidity=0.25,
                                     fgcolor=vc.BACKGROUND_COLOR)
        fig.add_trace(go.Bar(
            x=positions, y=values, name=name, marker=marker,
            text=[None if v is None else _signed(v) for v in values],
            textposition="outside", cliponaxis=False,
            textfont=dict(size=10, color=vc.BRIGHTER_TEXT_COLOR),
            customdata=[r.label for r in rows],
            hovertemplate=f"%{{customdata}}, {name.lower()}: %{{text}}<extra></extra>"))

    drawn = [v for _, values, _, _ in legs for v in values if v is not None] + [0.0]
    lo, hi = min(drawn), max(drawn)
    pad = (hi - lo) * 0.15 or 1.0
    fig.update_yaxes(title="change in contracts", range=[lo - pad, hi + pad],
                     gridcolor=vc.GRID_COLOR, zeroline=True,
                     zerolinecolor=vc.TEXT_COLOR, zerolinewidth=1)
    fig.update_xaxes(tickmode="array", tickvals=positions,
                     ticktext=[_tick_text(r, palette) for r in rows],
                     tickfont=dict(size=11), showgrid=False)
    # Left of this line is everyone together; right of it, who made it.
    fig.add_vline(x=0.5, line=dict(color=vc.TEXT_COLOR, width=1))

    span = (f"{interval.start:%Y-%m-%d} to {interval.end:%Y-%m-%d}, "
            f"{interval.weeks} report{'s' if interval.weeks != 1 else ''}")
    fig.update_layout(
        title=dict(text=f"{title + ': ' if title else ''}change in positions, {span}",
                   x=0.5, xanchor="center", yref="container", y=0.97, yanchor="top",
                   font=dict(color=vc.BRIGHTER_TEXT_COLOR, size=14)),
        template="plotly_dark", paper_bgcolor=vc.BACKGROUND_COLOR,
        plot_bgcolor=vc.BACKGROUND_COLOR, font=dict(color=vc.TEXT_COLOR),
        height=PANEL_HEIGHT, margin=dict(l=70, r=30, t=62, b=58),
        barmode="group", bargap=0.28, bargroupgap=0.06,
        legend=dict(orientation="h", x=0, xanchor="left", y=1, yanchor="bottom",
                    font=dict(size=11),
                    bgcolor="rgba(0,0,0,0)"))
    return fig
