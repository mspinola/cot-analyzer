"""The traces themselves: one function per panel, plus the primitives they share.

Everything here draws series onto an existing figure at a given (row, col). What each
panel *is* -- its label, whether the basis moves it, whether it needs a secondary axis
-- lives in components.plot_registry; this module only knows how to draw.
"""

import math

import cotmetrics.constants as const
import cotmetrics.indicators as indicators
import numpy as np
import pandas as pd
import plotly.graph_objects as go

import app_utils
import viz_constants as vc
from components.plot_colors import hex_to_rgba, lighten_hex
from components.plot_layout import BAR_GAP, get_nice_dtick, visible_weeks

# Legend names for the three positioning legs, in palette-slot order.
COMM_LABEL, LRG_LABEL, SML_LABEL = vc.LEG_LABELS_BY_SLOT

# Price OVERLAYS start switched off, one legend click from being drawn.
#
# An overlay is price on a second y-axis of a panel whose subject is something else.
# Two scales on one panel align arbitrarily, so where the green line crosses the
# series under it is an artifact of the two ranges rather than anything the data
# says, and it is the reading a price line invites. Opt-in keeps it available for
# the reader who wants the shape without asserting that relationship to everyone
# else. It is also the single most-drawn trace on these pages: eight panels of one
# stack each carry it.
#
# This is NOT price wherever price is the panel's own subject: the candlestick panel
# below and the categories facet's dedicated price row are not overlays, they have
# their own axis, and they keep drawing. `legendonly` rather than False so the entry
# is still in the legend to click.
PRICE_OVERLAY_VISIBILITY = "legendonly"


def update_legend(fig, showlegend, color_palette, show_price):
    """Legend entries for the standard series, drawn as empty traces.

    Lives with the traces rather than the layout because that is what it adds. The
    legend is a figure-level thing, but the entries in it are not.

    The entries are what a reader actually clicks: the real traces carry
    `showlegend=False` and the same `legendgroup`, and Plotly toggles a whole group
    from one entry. So the Price entry must start in the same state as the overlays
    it controls, or the legend would show an ungreyed Price over panels not drawing
    one, and the first click would hide what was already hidden.
    """
    if showlegend:
        add_legend_lines(fig, COMM_LABEL, color_palette[0])
        add_legend_lines(fig, LRG_LABEL, color_palette[1])
        add_legend_lines(fig, SML_LABEL, color_palette[2])
        if show_price:
            add_legend_lines(fig, "Price", color_palette[3],
                             visible=PRICE_OVERLAY_VISIBILITY)
    return fig


def add_legend_lines(fig, name, color, visible=True):
    fig.add_trace(go.Scatter(
        x=[None],
        y=[None],
        mode='lines',
        marker_color=color,
        marker=dict(opacity=1, line=dict(color=color, width=1)),
        legendgroup=name.lower(),
        visible=visible,
        showlegend=True,
        name=name
    ))
    return fig


def add_price_overlay(fig, df, row, col, color_palette):
    """The green price line on a positioning panel, off until asked for.

    Eight panels drew this with the same nine arguments. One call site means the
    visibility rule above is stated once rather than being eight things to keep in
    step, which is how the legend entry and the traces come apart.
    """
    add_trace_to_all(fig, df, const.CLOSING_PRICE, row, col, "Price",
                     color_palette[3], 3, secondary=True, opacity=0.6,
                     visible=PRICE_OVERLAY_VISIBILITY)
    # The "$" axis is drawn whether or not the line is, so it has to read correctly
    # while empty. Autorange fits VISIBLE traces, and with the only one switched off
    # Plotly falls back to its default: every panel printed a dollar axis running -1
    # to 4, which is both meaningless and, being partly negative, not a price.
    #
    # Set BEFORE each caller's own update_yaxes, which names different keys and
    # therefore merges rather than overwriting this.
    fig.update_yaxes(range=price_window_range(df), row=row, col=col,
                     secondary_y=True)
    return fig


def price_window_range(df, pad=0.10):
    """Price high and low over the weeks the chart opens on, with breathing room.

    The window rather than all of history, for the reason spelled out in
    category_traces._fit_range: `get_update_xaxes_for_plots` opens the chart on the
    last `visible_weeks()`, so an axis fitted to a market's whole price history can
    leave the visible stretch in a sliver of it. It is also what the reader gets the
    instant they switch the line on, and what the clientside autoscale would compute
    for them on their first pan.
    """
    if const.CLOSING_PRICE not in df.columns:
        return None
    window = df.iloc[max(0, len(df) - visible_weeks()):]
    lo, hi = window[const.CLOSING_PRICE].min(), window[const.CLOSING_PRICE].max()
    if pd.isna(lo) or pd.isna(hi):
        return None
    # A flat series still needs a band, scaled to its own magnitude: a fixed floor
    # would swamp a currency quoted near 1 and vanish on an index near 40,000.
    span = (hi - lo) or abs(hi) * pad or 1.0
    return [lo - span * pad, hi + span * pad]


def add_open_interest_legend(fig, color_palette):
    fig = add_legend_lines(fig, "Open Interest", color_palette[4])
    return fig


def _is_legend_stub(trace):
    """An entry drawn by `add_legend_lines`: one point at x=[None], no data."""
    x = getattr(trace, "x", None)
    return x is not None and len(x) == 1 and x[0] is None


def _legend_state(fig, name):
    """(drawn, labelled, stubs) for one series name across the whole figure.

    `labelled` covers the one case where a real trace carries its own entry rather
    than delegating to a stub: the basis-overlay panel draws Open Interest with
    `showlegend=True`.
    """
    drawn = labelled = False
    stubs = []
    for trace in fig.data:
        if trace.name != name:
            continue
        if _is_legend_stub(trace):
            stubs.append(trace)
        else:
            drawn = True
            labelled = labelled or bool(trace.showlegend)
    return drawn, labelled, stubs


def reconcile_legend_entries(fig, color_palette):
    """Make the legend describe what the assembled figure actually drew.

    Legend entries are added by ONE panel (row 1, col 1), which is the wrong scope
    for the two series that only some panels draw. Both directions went wrong:

    - A stack led by Net Positions drew price overlays on every later panel and no
      entry for them. That was invisible while the overlays drew themselves, costing
      only the ability to switch them off; with price opt-in it strands them, hidden
      with nothing in the legend to click. The MACD panel never adds entries at all,
      so leading with it stranded them the same way.
    - The reverse: a "Price" entry over a figure that draws no price, controlling
      nothing while claiming a line the reader can see (on Net Positions that line
      was Open Interest).

    Derived from the traces on the figure rather than from re-deriving which panel
    draws what, because the figure is the thing that has to be consistent. Same
    argument, and same shape, as `category_traces.ensure_price_legend_entry`.
    """
    for name, color, visible in (
            ("Price", color_palette[3], PRICE_OVERLAY_VISIBILITY),
            ("Open Interest", color_palette[4], True)):
        drawn, labelled, stubs = _legend_state(fig, name)
        if drawn and not labelled and not stubs:
            add_legend_lines(fig, name, color, visible=visible)
        elif not drawn and stubs:
            stale = {id(t) for t in stubs}
            fig.data = [t for t in fig.data if id(t) not in stale]
    return fig


def add_trace_to_all(fig, df, col_name, row, col, name, color, zorder, visible=True, is_bar=False, secondary=False, showlegend=False, opacity=1, dash=None, gl=True):
    """ Global Legend Toggle Logic: Show legend only once, but use legendgroups to link all 5 plots

    `gl=False` draws the line in SVG instead of WebGL. Plotly paints every WebGL trace on
    a canvas beneath the SVG layer, so a line that must sit ON TOP of an SVG fill has to
    be SVG itself, whatever order the traces are added in.
    """
    if is_bar:
        fig.add_trace(go.Bar(
            x=df.index,
            y=df[col_name],
            name=name,
            legendgroup=name.lower(),
            visible=visible,
            showlegend=False,
            opacity=0.8 if zorder == 2 else opacity,
            marker_color=color,
            zorder=zorder,
            marker=dict(opacity=1, line=dict(color=color, width=0.5))),
            row=row,
            col=col,
            secondary_y=secondary
        )
    else:
        line_dict = dict(color=color, width=1)
        if dash:
            line_dict["dash"] = dash
        fig.add_trace((go.Scattergl if gl else go.Scatter)(
            x=df.index,
            y=df[col_name],
            name=name,
            legendgroup=name.lower(),
            visible=visible,
            showlegend=showlegend,
            opacity=0.8 if zorder == 2 else opacity,
            line=line_dict
            ),
            row=row,
            col=col,
            secondary_y=secondary
        )


def fast_add_vrects(fig, segments, fillcolor, subplots):
    """
    Dramatically faster way to add many vertical rectangles to subplots
    by bypassing individual validation and layout updates.
    subplots: list of (row, col) tuples
    """
    if not segments or not subplots:
        return

    shapes = list(fig.layout.shapes) if fig.layout.shapes else []
    resolved_refs = []
    for r, c in subplots:
        fig.add_vrect(x0=0, x1=1, row=r, col=c)
        dummy = fig.layout.shapes[-1]
        resolved_refs.append((dummy.xref, dummy.yref))
        fig.layout.shapes = fig.layout.shapes[:-1]

    for start_date, end_date in segments:
        for xref, yref in resolved_refs:
            shapes.append(dict(
                type="rect",
                x0=start_date, x1=end_date,
                y0=0, y1=1,
                xref=xref, yref=yref,
                fillcolor=fillcolor,
                layer="below",
                line_width=0
            ))
    fig.update_layout(shapes=shapes)


def format_pct(value):
    """A share of open interest in percent, to one place, negatives in parentheses."""
    if value is None or pd.isna(value):
        return "n/a"
    body = f"{abs(float(value)):.1f}%"
    return f"({body})" if value < 0 else body


def get_open_interest_percent_plot(fig, df, row, col, color_palette, range_weeks=None,
                                   midweek=None, superseded=None):
    """Net position as a percent of open interest, in the Net Positions column view.

    The same three bar series, zero line, range band and top-left readout as
    `get_net_pos_plot`, on the percent columns, so the two panels read side by side:
    that one always in contracts, this one always as a share of the market. A print
    that is a record in contracts and ordinary here is a bigger market, not a bigger
    bet. No price and no second axis, for the reason given there.

    `midweek` is the same frame the Net Positions panel takes
    (`CotIndexer.get_midweek_levels`); this panel reads its percent columns and
    draws the same ticks and open bars, printed in percent. `superseded` likewise:
    the band reads its percent column.
    """
    return get_net_pos_plot(fig, df, const.COMM_PCT_OI, const.LARGE_PCT_OI,
                            const.SMALL_PCT_OI, row, col, color_palette,
                            y_title="% of OI", range_weeks=range_weeks,
                            value_format=format_pct, midweek=midweek,
                            superseded=superseded)


def get_willco_plot(fig, df, row, col, color_palette, show_price=True):
    add_trace_to_all(fig, df, const.WILLCO_ALIAS, row, col, "Willco", color_palette[0], 0, showlegend=False)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )
    fig.add_hline(y=const.WILLCO_MIN_THRESHOLD, line_dash="dot", line_color='red', opacity=0.4, row=row, col=col)
    fig.add_hline(y=const.WILLCO_MAX_THRESHOLD, line_dash="dot", line_color='green', opacity=0.5, row=row, col=col)
    fig.update_yaxes(
        title="WILLCO",
        row=row, col=col,
        showgrid=False,
        zeroline=False,
        gridcolor=vc.EMPTY_COLOR,
        secondary_y=False,
        fixedrange=True
    )
    fig.add_hrect(y0=const.WILLCO_MAX_THRESHOLD, y1=100, fillcolor="green", opacity=0.05, line_width=0, row=row, col=col)
    fig.add_hrect(y0=0, y1=const.WILLCO_MIN_THRESHOLD, fillcolor="red", opacity=0.07, line_width=0, row=row, col=col)

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


def get_spearman_plot(fig, df, row, col, color_palette, show_price=True):
    add_trace_to_all(fig, df, const.COMMS_SPEARMAN, row, col, COMM_LABEL, color_palette[0], 0)
    add_trace_to_all(fig, df, const.LRG_SPEARMAN, row, col, LRG_LABEL, color_palette[1], 1)
    add_trace_to_all(fig, df, const.SML_SPEARMAN, row, col, SML_LABEL, color_palette[2], 2)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )

    if const.COMMS_SPEARMAN_REGIME_SHIFT in df.columns:
        comm_momentum_col = const.COMM_MOMENTUM
        if comm_momentum_col in df.columns:
            bullish_mask = df[const.COMMS_SPEARMAN_REGIME_SHIFT] & (df[comm_momentum_col] > 0)
            bearish_mask = df[const.COMMS_SPEARMAN_REGIME_SHIFT] & (df[comm_momentum_col] <= 0)
        else:
            bullish_mask = df[const.COMMS_SPEARMAN_REGIME_SHIFT]
            bearish_mask = pd.Series(False, index=df.index)

        bull_segments = []
        bull_id = (bullish_mask != bullish_mask.shift()).cumsum()
        for _, block in df[bullish_mask].groupby(bull_id[bullish_mask].values):
            if not block.empty:
                x0 = block.index[0]
                x1 = block.index[-1]
                if x0 == x1:
                    x0 = x0 - pd.Timedelta(days=3)
                    x1 = x1 + pd.Timedelta(days=3)
                bull_segments.append((x0, x1))
        fast_add_vrects(fig, bull_segments, "rgba(0, 255, 0, 0.2)", [(row, col)])

        bear_segments = []
        bear_id = (bearish_mask != bearish_mask.shift()).cumsum()
        for _, block in df[bearish_mask].groupby(bear_id[bearish_mask].values):
            if not block.empty:
                x0 = block.index[0]
                x1 = block.index[-1]
                if x0 == x1:
                    x0 = x0 - pd.Timedelta(days=3)
                    x1 = x1 + pd.Timedelta(days=3)
                bear_segments.append((x0, x1))
        fast_add_vrects(fig, bear_segments, "rgba(255, 0, 0, 0.2)", [(row, col)])

    fig.update_yaxes(
        title="correlation",
        row=row, col=col,
        showgrid=True,
        zeroline=True,
        gridcolor=vc.GRID_COLOR,
        secondary_y=False,
        fixedrange=True
    )

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


# Which group the range band sits behind, by position in the (comms, lrg, sml)
# column triple. Commercials by default: the models, the crowd board and WILLCO all
# read the commercial side, so the band shows the same series they judge.
# Non-Commercials are near enough its mirror that the reading carries across.
RANGE_BAND_GROUPS = {"comms": 0, "lrg": 1, "sml": 2}
# The band is its two edges only. It was filled, first at 0.10 and then at 0.05, and at
# both it read as a red wash behind the panel that pulled the eye off the bars it is
# there to frame; the fill was removed on 2026-12-05. The edge was halved from 0.35 in
# the same earlier pass.
RANGE_BAND_EDGE_ALPHA = 0.20


def net_range_band(series, weeks, superseded=None):
    """Rolling low and high of a net-position series over the lookback.

    `weeks + 1` observations, `min_periods` the same, so the band is exactly the
    range the COT index is scored against: `CotIndexer.process_lookback` slices
    `iloc[idx - weeks : idx + 1]`, and the crowd board's windows follow the same
    rule. A bar touching the band's top edge is therefore an index of 100, and one
    on its bottom edge an index of 0. The first `weeks` rows are NaN rather than a
    partial range, because a band that narrows toward the left edge of the data
    reads as "positioning was less extreme back then", which is not what it means.

    `superseded` keeps that true on the latest-report view, where the index also
    counts the Monday snapshots that Friday's reports replaced: it is that quantity
    for those reports (`controls.superseded_levels`), and the band then spans every
    report in the lookback, as the index does (`indicators.every_report_range`, so
    the window is cotmetrics' and not a copy of it). A Monday tick is therefore
    never outside the band, and it can be what sets an edge. None is the rows alone.

    Computed over the whole series and clipped to the view by the axis, never over
    the visible window: a range that starts fresh at the left edge of the chart is
    a one-week range on its first bar and a lookback only by its last.
    """
    return indicators.every_report_range(series, superseded, int(weeks))


def format_net(value):
    """Accounting-style net position: thousands separated, negatives in parentheses.

    Contracts print as whole numbers; the OI-normalized basis, a fraction inside +/-1,
    prints to three places. Magnitude decides, not integrality: a stitched market (a
    big contract plus its mini at a fraction) carries fractional contract counts, and
    reading "not a whole number" as "a share of open interest" printed the Dow's
    commercials as (12615.500). A share cannot exceed one, so anything beyond it is
    contracts and is rounded to the contract.
    """
    if value is None or pd.isna(value):
        return "n/a"
    v = float(value)
    body = f"{abs(v):.3f}" if abs(v) <= 1 and v != int(v) else f"{abs(round(v)):,.0f}"
    return f"({body})" if v < 0 else body


def _add_net_range_band(fig, df, col_name, group_name, row, col, color, weeks,
                        superseded=None):
    """Outline one group's rolling range behind its bars.

    Two scatters, low then high, unfilled (see RANGE_BAND_EDGE_ALPHA), in the group's
    legendgroup so the legend click that hides the bars hides their band too. Hover is skipped:
    the bar already answers "what was the position", and the band's edges are read
    against it, not in a tooltip. Tinted with the group's own palette slot rather
    than a neutral grey, so the band says which group it belongs to.
    """
    extra = (superseded[col_name] if superseded is not None
             and col_name in getattr(superseded, "columns", ()) else None)
    lo, hi = net_range_band(df[col_name], weeks, extra)
    name = f"{group_name} {weeks}-wk range"
    common = dict(x=df.index, mode="lines", name=name, legendgroup=group_name.lower(),
                  showlegend=False, hoverinfo="skip", zorder=-1,
                  line=dict(color=hex_to_rgba(color, RANGE_BAND_EDGE_ALPHA), width=1))
    fig.add_trace(go.Scatter(y=lo, **common), row=row, col=col, secondary_y=False)
    fig.add_trace(go.Scatter(y=hi, **common), row=row, col=col, secondary_y=False)
    return lo, hi


def _add_latest_net_readout(fig, df, cols, row, col, color_palette, value_format=None,
                            pending=None):
    """The latest print of each group, in the panel's top-left corner.

    `pending` is a mid-week snapshot newer than the last weekly bar (a Series named
    by its date, see `_add_midweek_marks`). It prints as a second line under the
    weekly one, dated, so the first line stays the weekly print whatever the day.

    An annotation on this panel rather than values in the legend: the legend is
    figure-wide and its three entries toggle every panel of the stack, most of which
    are not drawing net positions. Each value takes its group's colour, so the line
    reads without labels once the legend has taught them. The band's lookback is
    not named here (removed 2026-12-11): the window is the market's own, set
    elsewhere, and the note crowded a line meant for the three prints.
    """
    if df.empty:
        return
    latest = df.iloc[-1]
    value_format = value_format or format_net
    parts = []
    for (name, c), color in zip(cols, color_palette[:3]):
        value = latest[c] if c in df.columns else None
        parts.append(f'<span style="color:{color}">{name} {value_format(value)}</span>')
    text = "&nbsp;&nbsp;".join(parts)
    if pending is not None:
        mid = [f'<span style="color:{MIDWEEK_INK}">{midweek_label(pending.name)}</span>']
        for (_name, c), color in zip(cols, color_palette[:3]):
            mid.append(f'<span style="color:{color}">{value_format(pending.get(c))}</span>')
        text += "<br>" + "&nbsp;&nbsp;".join(mid)
    fig.add_annotation(
        row=row, col=col, xref="x domain", yref="y domain", x=0.01, y=0.98,
        xanchor="left", yanchor="top", showarrow=False, align="left",
        text=text, font=dict(size=10),
        name="net_latest_readout")


# --- mid-week marks on Net Positions ----------------------------------------------
#
# Since the 2026-12-16 release the CFTC publishes two reports a week. The bars stay
# weekly (cotdata ADR-0004: every index and lookback counts one row a week), and the
# other report, Monday's positions, is drawn ON them rather than beside them:
#
#   * a tick across each bar, at where that group stood on the Monday of the bar's
#     own week. A tick beyond the bar's end is a position that shrank from Monday to
#     Wednesday; a tick inside the bar is one that grew.
#   * an open (outlined) bar in the coming week's slot, for a Monday snapshot whose
#     weekly report is not out. That is the state from each Wednesday release to the
#     Friday one, and all week when a holiday drops the Friday release.
#
# Feeding the Monday rows to the bar traces instead was tried on a mock and is wrong
# three ways: Plotly sizes bars from the smallest gap between dates, so every bar in
# the panel thins to 2/7 of its width, history included; the range band, which
# counts rows, starts shrinking toward half its window; and the readout names the
# Monday print as the latest.
#
# Both marks are lines in DATA coordinates, not markers: a marker has a pixel size,
# and at the three-year view a bar is under two pixels wide, so a fixed-size tick
# smears across its neighbours. A segment as wide as the bar scales with the zoom.

#: The ink of a mid-week tick and of the readout's mid-week date. Neutral, not a
#: group colour: the tick sits on a bar that already says which group it is.
MIDWEEK_INK = vc.BRIGHTER_TEXT_COLOR
MIDWEEK_TICK_WIDTH = 2
MIDWEEK_OPEN_BAR_WIDTH = 1.5
#: Monday's snapshot belongs to the weekly row that follows it within this many
#: days. Two in an ordinary week; the slack covers a weekly report dated late.
MIDWEEK_PAIR_DAYS = 6
#: Where a weekly bar would stand for a Monday snapshot that has none: the
#: Wednesday of the same week.
MIDWEEK_TO_WEEKLY_DAYS = 2
MIDWEEK_NAME_SUFFIX = " mid-week"


def midweek_label(date):
    """How a mid-week snapshot is dated in the readout and the hover: `Mon Dec 14`."""
    return pd.Timestamp(date).strftime("%a %b %-d")


def bar_slots(index, groups=3, gap=BAR_GAP):
    """`(width, centres)` of `groups` side-by-side bars on a date axis, as Timedeltas.

    `centres[k]` is the offset of group k's bar centre from the row's date. This is
    Plotly's own grouped-bar arithmetic (the slot is the smallest gap between
    dates, less the bar gap, split evenly), stated here so the marks can be placed
    without asking the browser. `_add_midweek_marks` also PINS the bars to it, so
    the two agree by construction rather than by two implementations matching.
    """
    dates = pd.DatetimeIndex(index)
    step = pd.Series(dates).diff().min() if len(dates) > 1 else pd.Timedelta(days=7)
    if pd.isna(step) or step <= pd.Timedelta(0):
        step = pd.Timedelta(days=7)
    width = step * (1 - gap) / groups
    return width, [width * (k - (groups - 1) / 2) for k in range(groups)]


def split_midweek(weekly_index, midweek):
    """`(paired, pending)`: which mid-week rows sit on a bar, and which have none.

    `paired` is a list of `(snapshot_date, weekly_date)`, the weekly row being the
    first one after the snapshot and within MIDWEEK_PAIR_DAYS of it. `pending` is
    the snapshot dates with no such row: the newest one before its Friday release,
    and any week where a holiday dropped that release.
    """
    weekly = pd.DatetimeIndex(weekly_index)
    paired, pending = [], []
    for date in pd.DatetimeIndex(midweek.index):
        pos = weekly.searchsorted(date, side="right")
        if pos < len(weekly) and weekly[pos] - date <= pd.Timedelta(days=MIDWEEK_PAIR_DAYS):
            paired.append((date, weekly[pos]))
        else:
            pending.append(date)
    return paired, pending


def pending_midweek(weekly_index, midweek):
    """The newest mid-week row, if it is newer than the last weekly row, else None.

    A Series named by its snapshot date. This is the one mid-week reading that is
    NEWS: between a Wednesday release and the Friday one it is the latest data
    there is, and once the weekly row lands it has been superseded.
    """
    if midweek is None or midweek.empty or len(weekly_index) == 0:
        return None
    newest = pd.DatetimeIndex(midweek.index).max()
    if newest <= pd.DatetimeIndex(weekly_index)[-1]:
        return None
    return midweek.loc[newest]


def _add_midweek_marks(fig, df, midweek, cols, names, row, col, color_palette, bars,
                       value_format=None):
    """Ticks and open bars for the mid-week snapshots (see the block comment above).

    `bars` are the panel's three bar traces, in `cols` order. They are pinned to
    `bar_slots` here, which changes one thing a reader can see: hiding a group from
    the legend leaves its slot empty instead of widening the other two. That is the
    price of marks that cannot drift off their bars, and it applies only to a
    market that has mid-week rows.

    Each mark joins its group's legendgroup, so hiding a group hides its marks.
    `value_format` prints the hover values, in the panel's own units; None is
    `format_net` (contracts). Returns the newest pending snapshot as a Series named
    by its date, or None.
    """
    value_format = value_format or format_net
    width, centres = bar_slots(df.index)
    half = width / 2
    width_ms = width / pd.Timedelta(milliseconds=1)
    for bar, centre in zip(bars, centres):
        bar.width = width_ms
        bar.offset = (centre - half) / pd.Timedelta(milliseconds=1)

    paired, pending = split_midweek(df.index, midweek)
    for slot, (c, name) in enumerate(zip(cols, names)):
        if c not in midweek.columns:
            continue
        common = dict(mode="lines", legendgroup=name.lower(), showlegend=False, zorder=3)

        xs, ys, text = [], [], []
        for snap, week in paired:
            value = midweek.at[snap, c]
            if pd.isna(value):
                continue
            centre = week + centres[slot]
            xs += [centre - half, centre + half, None]
            ys += [value, value, None]
            text += [f"{name} {midweek_label(snap)}: {value_format(value)}"] * 2 + [None]
        if xs:
            fig.add_trace(go.Scatter(
                x=xs, y=ys, text=text, hovertemplate="%{text}<extra></extra>",
                name=name + MIDWEEK_NAME_SUFFIX,
                line=dict(color=MIDWEEK_INK, width=MIDWEEK_TICK_WIDTH), **common),
                row=row, col=col, secondary_y=False)

        xs, ys, text = [], [], []
        for snap in pending:
            value = midweek.at[snap, c]
            if pd.isna(value):
                continue
            centre = snap + pd.Timedelta(days=MIDWEEK_TO_WEEKLY_DAYS) + centres[slot]
            xs += [centre - half, centre - half, centre + half, centre + half, None]
            ys += [0, value, value, 0, None]
            text += [f"{name} {midweek_label(snap)}: {value_format(value)}"] * 4 + [None]
        if xs:
            fig.add_trace(go.Scatter(
                x=xs, y=ys, text=text, hovertemplate="%{text}<extra></extra>",
                name=name + MIDWEEK_NAME_SUFFIX + " (pending)",
                line=dict(color=color_palette[slot], width=MIDWEEK_OPEN_BAR_WIDTH),
                **common),
                row=row, col=col, secondary_y=False)

    return pending_midweek(df.index, midweek)


OI_LESS_SPREAD_NAME = "OI excluding spreads"
OI_LESS_SPREAD_DASH = "dot"
OI_NAME = "Open Interest"
#: How wide a mid-week tick is drawn on a LINE panel, centred on its snapshot date.
#: In days, so it scales with the zoom like the ticks on the bars do. Two days is
#: the gap from Monday's snapshot to the weekly one, so neighbouring marks never
#: touch.
MIDWEEK_LINE_TICK_DAYS = 2


def _add_open_interest_midweek(fig, df, midweek, row, col, color):
    """The mid-week snapshots on the Open Interest line. Returns the pending one.

    Open interest is a level the report states, so a Monday figure can stand beside
    the weekly line with nothing recomputed. The line itself stays weekly:

      * a short tick at each past Monday, at that day's open interest and on its own
        date, between the two weekly points either side. A tick off the line is open
        interest that moved and came back inside the week.
      * for a Monday whose weekly report is not out, a hollow point joined to the
        end of the line by a dotted segment: the idiom the index panel uses for its
        newest Monday, here on a raw figure, so nothing about it is provisional.

    The ticks are neutral ink and the pending point takes the line's colour, as on
    the Net Positions bars. All of it sits in the Open Interest legendgroup. Only
    the total has mid-week marks: the excluding-spreads line comes from the
    category reports, which this frame does not carry.
    """
    if const.OPEN_INTEREST not in midweek.columns:
        return None
    paired, pending_dates = split_midweek(df.index, midweek)
    common = dict(legendgroup=OI_NAME.lower(), showlegend=False, zorder=3)
    half = pd.Timedelta(days=MIDWEEK_LINE_TICK_DAYS) / 2

    xs, ys, text = [], [], []
    for snap, _week in paired:
        value = midweek.at[snap, const.OPEN_INTEREST]
        if pd.isna(value):
            continue
        xs += [snap - half, snap + half, None]
        ys += [value, value, None]
        text += [f"{OI_NAME} {midweek_label(snap)}: {format_net(round(value))}"] * 2 + [None]
    if xs:
        fig.add_trace(go.Scatter(
            x=xs, y=ys, text=text, hovertemplate="%{text}<extra></extra>", mode="lines",
            name=OI_NAME + MIDWEEK_NAME_SUFFIX,
            line=dict(color=MIDWEEK_INK, width=MIDWEEK_TICK_WIDTH), **common),
            row=row, col=col, secondary_y=False)

    pending = pending_midweek(df.index, midweek)
    value = None if pending is None else pending.get(const.OPEN_INTEREST)
    if value is None or pd.isna(value):
        return None
    last = df[const.OPEN_INTEREST].dropna()
    if len(last):
        fig.add_trace(go.Scatter(
            x=[last.index[-1], pending.name], y=[last.iloc[-1], value], mode="lines",
            name=OI_NAME + MIDWEEK_NAME_SUFFIX + " (link)", hoverinfo="skip",
            line=dict(color=color, width=1, dash=PROVISIONAL_DASH), **common),
            row=row, col=col, secondary_y=False)
    fig.add_trace(go.Scatter(
        x=[pending.name], y=[value], mode="markers",
        name=OI_NAME + MIDWEEK_NAME_SUFFIX + " (pending)",
        hovertemplate=(f"{OI_NAME} {midweek_label(pending.name)}: "
                       f"{format_net(round(value))}<extra></extra>"),
        marker=dict(symbol="circle-open", size=PROVISIONAL_MARKER_SIZE, color=color,
                    line=dict(width=2)),
        **common), row=row, col=col, secondary_y=False)
    return pending


def get_open_interest_plot(fig, df, row, col, color_palette, less_spread=None, midweek=None):
    """Open Interest on a panel of its own, on one axis.

    For a stack that would otherwise carry it on the Net Positions panel's second
    axis, behind the bars and the range band, where it is one more line crossing a
    panel that is already full, on a scale unrelated to the one beside it. Fitted to
    the window the chart opens on, like the panels around it.

    `less_spread` is the same open interest with the reportable spread positions
    taken out (`category_traces.open_interest_less_spread`), drawn dotted in the same
    colour. A spread is one trader long one month and short another, so it adds to
    the total without anyone taking a side, and it swells at every roll: the gap
    between the two lines is the spreading, and the dotted line is what is left when
    a jump in the total was only a roll. In the Open Interest legendgroup, so the one
    legend entry switches both. Only the category reports break spreading out for
    every reportable group, so a market with neither report draws the total alone.

    `midweek` is the mid-week snapshots for this market
    (`CotIndexer.get_midweek_levels`), drawn on the total by
    `_add_open_interest_midweek`. None or empty draws the panel exactly as before;
    `df` and both lines stay weekly either way.
    """
    if const.OPEN_INTEREST not in df.columns:
        return fig
    add_trace_to_all(fig, df, const.OPEN_INTEREST, row, col, OI_NAME,
                     color_palette[4], 0)
    weeks_to_view = 52 if app_utils.is_mobile() else const.DEFAULT_WEEKS_TO_VIEW
    start = max(0, len(df) - weeks_to_view)
    window = df[const.OPEN_INTEREST].iloc[start:]
    has_less_spread = False
    if less_spread is not None:
        less_spread = less_spread.reindex(df.index)
        if less_spread.notna().any():
            has_less_spread = True
            fig.add_trace(go.Scattergl(
                x=df.index, y=less_spread, name=OI_LESS_SPREAD_NAME,
                legendgroup="open interest", showlegend=False,
                line=dict(color=color_palette[4], width=1, dash=OI_LESS_SPREAD_DASH)),
                row=row, col=col, secondary_y=False)
            window = pd.concat([window, less_spread.iloc[start:]])
    pending = None
    if midweek is not None and not midweek.empty and len(df):
        pending = _add_open_interest_midweek(fig, df, midweek, row, col, color_palette[4])
        if const.OPEN_INTEREST in midweek.columns and start < len(df):
            # A tick or the pending point beyond the weekly line must not be clipped.
            window = pd.concat([window, midweek.loc[midweek.index >= df.index[start],
                                                    const.OPEN_INTEREST]])
    if has_less_spread or pending is not None:
        _add_open_interest_readout(fig, df[const.OPEN_INTEREST],
                                   less_spread if has_less_spread else None,
                                   row, col, color_palette[4], pending=pending)
    lo, hi = window.min(), window.max()
    y_range = None
    if not (pd.isna(lo) or pd.isna(hi)):
        pad = (hi - lo) * 0.1 or max(abs(hi) * 0.1, 1000)
        y_range = [max(lo - pad, 0), hi + pad]
    fig.update_yaxes(title="contracts", row=row, col=col, range=y_range,
                     gridcolor=vc.GRID_COLOR, zeroline=False, secondary_y=False,
                     fixedrange=True)
    return fig


def _add_open_interest_readout(fig, total, less_spread, row, col, color, pending=None):
    """Name the two lines on the panel, with their latest prints.

    The legend has one Open Interest entry for the whole figure, so it cannot say
    which line is which; the dotted one is named here, as dotted. Read at the latest
    week that has both, since the category report can start later than the legacy one.

    `pending` is a mid-week snapshot newer than the last weekly point (see
    `_add_open_interest_midweek`). It prints as a second, dated line, so the first
    line stays the weekly print whatever the day. With no excluding-spreads line the
    first line is the weekly total alone.
    """
    text = None
    if less_spread is not None:
        both = pd.concat([total, less_spread], axis=1).dropna()
        if not both.empty:
            t, ls = both.iloc[-1]
            text = (f'<span style="color:{color}">{OI_NAME} {format_net(round(t))}'
                    f'&nbsp;&nbsp;excluding spreads (dotted) {format_net(round(ls))}</span>')
    value = None if pending is None else pending.get(const.OPEN_INTEREST)
    if value is not None and not pd.isna(value):
        if text is None:
            latest = total.dropna()
            if latest.empty:
                return
            text = (f'<span style="color:{color}">{OI_NAME} '
                    f'{format_net(round(latest.iloc[-1]))}</span>')
        text += (f'<br><span style="color:{MIDWEEK_INK}">{midweek_label(pending.name)}</span>'
                 f'&nbsp;&nbsp;<span style="color:{color}">{format_net(round(value))}</span>')
    if text is None:
        return
    fig.add_annotation(
        row=row, col=col, xref="x domain", yref="y domain", x=0.01, y=0.98,
        xanchor="left", yanchor="top", showarrow=False, align="left",
        text=text, font=dict(size=10), name="open_interest_readout")


def get_net_pos_plot(fig, df, comms_col, lrg_col, sml_col, row, col, color_palette, show_flips=False, y_title="net position",
                     range_weeks=None, range_group="comms", value_format=None, midweek=None,
                     superseded=None):
    """Three net-position bar series, on one axis.

    `value_format` prints the readout's values; None is `format_net` (contracts).

    `midweek` is the mid-week snapshots for this market (`CotIndexer.get_midweek_levels`,
    read on this panel's own three columns, indexed by snapshot date), drawn as ticks on the weekly
    bars and open bars for a week still waiting on its weekly report (see
    `_add_midweek_marks`). None or empty draws the panel exactly as before. `df`
    stays weekly either way: the bars, the band and the readout's first line never
    read a mid-week row.

    `range_weeks` outlines one group's rolling range (see `net_range_band`) behind the
    bars, so the reader sees where the latest bar sits inside its own lookback in
    the units of the bars themselves, which is the COT index without leaving the
    contracts scale. None draws no band; the aggregation page passes None, since a
    sum across markets with different custom lookbacks has no single window.
    `range_group` names which group, a key of RANGE_BAND_GROUPS. `superseded` is the
    market's replaced reports (`controls.superseded_levels`), which the band counts
    where the index does; None draws the band over the bars alone.

    No price here, and no Open Interest: it used to ride a second axis behind the
    bars, on a scale unrelated to theirs, and now has a panel of its own
    (`get_open_interest_plot`). So this panel takes no `show_price`, and
    `reconcile_legend_entries` settles the figure-wide question of whether a stack
    containing it needs a Price entry.
    """
    weeks_to_view = 52 if app_utils.is_mobile() else const.DEFAULT_WEEKS_TO_VIEW
    start_idx = max(0, len(df) - weeks_to_view)

    # Scale y-axes to the visible range so the bars aren't squished by historical extremes
    import pandas as pd
    visible_df = df.iloc[start_idx:]

    cols = [c for c in [comms_col, lrg_col, sml_col] if c in visible_df.columns]
    max_pos = visible_df[cols].max().max() if cols else 1000
    min_pos = visible_df[cols].min().min() if cols else -1000

    band_cols = (comms_col, lrg_col, sml_col)
    band_names = vc.LEG_LABELS_BY_SLOT
    if range_weeks is not None and range_weeks > 0:
        slot = RANGE_BAND_GROUPS[range_group]
        band_col = band_cols[slot]
        if band_col in df.columns:
            lo, hi = _add_net_range_band(fig, df, band_col, band_names[slot], row, col,
                                         color_palette[slot], range_weeks,
                                         superseded=superseded)
            # The band's edges at the left of the view reflect bars before it, so
            # the axis fitted to the visible bars alone can clip them.
            band_lo, band_hi = lo.iloc[start_idx:].min(), hi.iloc[start_idx:].max()
            if not pd.isna(band_hi):
                max_pos = max(max_pos, band_hi) if not pd.isna(max_pos) else band_hi
            if not pd.isna(band_lo):
                min_pos = min(min_pos, band_lo) if not pd.isna(min_pos) else band_lo
    has_midweek = midweek is not None and not midweek.empty
    if has_midweek and len(visible_df):
        # A tick or an open bar past the tallest weekly bar must not be clipped.
        shown = midweek.loc[midweek.index >= visible_df.index[0],
                            [c for c in band_cols if c in midweek.columns]]
        if shown.size and not pd.isna(shown.max().max()):
            max_pos = shown.max().max() if pd.isna(max_pos) else max(max_pos, shown.max().max())
            min_pos = shown.min().min() if pd.isna(min_pos) else min(min_pos, shown.min().min())
    if pd.isna(max_pos):
        max_pos = 1000
    if pd.isna(min_pos):
        min_pos = -1000
    pos_padding = (max_pos - min_pos) * 0.1
    # Fall back relative to the series' own scale. A fixed 1000-contract floor would
    # swamp the OI-normalized basis, where the whole series lives inside +/-1.
    if pos_padding == 0:
        pos_padding = abs(max_pos) * 0.1 or 1.0
    y_range = [min_pos - pos_padding, max_pos + pos_padding]


    add_trace_to_all(fig, df, comms_col, row, col, COMM_LABEL, color_palette[0], 0, is_bar=True, opacity=0.8)
    add_trace_to_all(fig, df, lrg_col, row, col, LRG_LABEL, color_palette[1], 1, is_bar=True, opacity=0.8)
    add_trace_to_all(fig, df, sml_col, row, col, SML_LABEL, color_palette[2], 2, is_bar=True, opacity=0.7)

    pending = None
    if has_midweek:
        pending = _add_midweek_marks(fig, df, midweek, band_cols, band_names, row, col,
                                     color_palette, bars=fig.data[-3:],
                                     value_format=value_format)

    y_dtick = get_nice_dtick(y_range[1] - y_range[0])

    import numpy as np
    y_ticks = np.arange(math.ceil(y_range[0] / y_dtick) * y_dtick, y_range[1] + y_dtick/2, y_dtick).tolist()

    fig.update_yaxes(
        title=y_title,
        row=row, col=col,
        range=y_range,
        showgrid=False,
        zeroline=False,
        matches=None,
        gridcolor=vc.EMPTY_COLOR,
        secondary_y=False,
        fixedrange=False,
        tickmode="array",
        tickvals=y_ticks,
        autorange=False
    )

    # Manually draw the zero line to avoid Plotly's dual-axis zeroline alignment bug
    fig.add_hline(
        y=0,
        line_width=2,
        line_color="rgba(255, 255, 255, 0.15)",
        layer="below",
        row=row,
        col=col,
        secondary_y=False
    )

    if show_flips:
        flip_dates = df[df[const.LARGE_FLIP]].index
        for flip_date in flip_dates:
            # Determine color based on the direction of the flip
            is_bullish = df.loc[flip_date, const.LARGE_NET] > 0
            line_color = "rgba(0, 255, 0, 0.4)" if is_bullish else "rgba(255, 0, 0, 0.4)"

            # Add vertical line across all subplots
            fig.add_vline(
                x=flip_date,
                line_width=2,
                line_color=line_color,
                layer="below",
                row=row,  # "all" Spans all active subplots
                col=1
            )

    _add_latest_net_readout(fig, df, list(zip(band_names, band_cols)), row, col,
                            color_palette, value_format=value_format, pending=pending)

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price=False)
    return fig


#: The provisional index point: hollow, so it cannot be read as one more point of the
#: solid weekly line, and joined to that line by a dotted segment so it is plainly
#: the same series continued rather than a stray marker.
PROVISIONAL_SUFFIX = " provisional"
PROVISIONAL_MARKER_SIZE = 9
PROVISIONAL_DASH = "dot"


def provisional_text(pending, cols):
    """`Mon Jan 25 provisional: 95 · 8 · 2`, or None when any leg is missing."""
    values = [pending.get(c) for c in cols]
    if any(v is None or pd.isna(v) for v in values):
        return None
    return (f"{midweek_label(pending.name)}{PROVISIONAL_SUFFIX}: "
            + " · ".join(f"{v:.0f}" for v in values))


def add_provisional_index(fig, df, midweek, cols, names, row, col, color_palette):
    """The newest Monday snapshot's provisional index, one hollow point per group.

    `midweek` is `CotIndexer.get_midweek_index` (the index aliases by snapshot
    date). Only the PENDING snapshot is drawn (`pending_midweek`): a past Monday
    has been superseded by its own week's point, and a hollow dot between every
    pair of points on three lines is clutter that says nothing the line does not.

    Drawing only. The setup shading (`plot_registry._setup_highlight`) and the page
    title's verdict colour read the weekly frame and never see this: a provisional
    reading past a threshold is a description of Monday, not a setup.

    SVG traces, not WebGL, and in the group's legendgroup: they must sit above the
    lines and hide with them. Returns the pending row, or None.
    """
    pending = pending_midweek(df.index, midweek)
    if pending is None:
        return None
    for slot, (c, name) in enumerate(zip(cols, names)):
        value = pending.get(c)
        if value is None or pd.isna(value) or c not in df.columns:
            continue
        last = df[c].dropna()
        common = dict(legendgroup=name.lower(), showlegend=False, zorder=3)
        if len(last):
            fig.add_trace(go.Scatter(
                x=[last.index[-1], pending.name], y=[last.iloc[-1], value], mode="lines",
                name=name + PROVISIONAL_SUFFIX + " (link)", hoverinfo="skip",
                line=dict(color=color_palette[slot], width=1, dash=PROVISIONAL_DASH),
                **common), row=row, col=col, secondary_y=False)
        fig.add_trace(go.Scatter(
            x=[pending.name], y=[value], mode="markers",
            name=name + PROVISIONAL_SUFFIX,
            hovertemplate=(f"{name} {midweek_label(pending.name)}"
                           f"{PROVISIONAL_SUFFIX}: %{{y:.0f}}<extra></extra>"),
            marker=dict(symbol="circle-open", size=PROVISIONAL_MARKER_SIZE,
                        color=color_palette[slot], line=dict(width=2)),
            # The axis is fixed at 0-100 and a reading AT an edge is the one most
            # worth seeing, so the marker is not cut in half by the plot area.
            cliponaxis=False,
            **common), row=row, col=col, secondary_y=False)
    return pending


def get_index_plot(fig, df, comms_col, lrg_col, sml_col, row, col, color_palette, min_threshold=None, max_threshold=None, show_price=True, smooth_indexing=False, midweek=None):
    """`midweek`: the provisional index of the mid-week reports, see
    `add_provisional_index`. None draws the panel exactly as before. Not drawn on
    a smoothed panel: the lines there are four-week means, and an unsmoothed point
    hung off the end of one would read as a jump that is only the missing average.
    """
    # Create a temporary smoothed copy of the dataframe for plotting
    plot_df = df.copy()
    if smooth_indexing:
        plot_df[comms_col] = plot_df[comms_col].rolling(window=4).mean()
        plot_df[lrg_col] = plot_df[lrg_col].rolling(window=4).mean()
        plot_df[sml_col] = plot_df[sml_col].rolling(window=4).mean()
    add_trace_to_all(fig, plot_df, comms_col, row, col, COMM_LABEL, color_palette[0], 0)
    add_trace_to_all(fig, plot_df, lrg_col, row, col, LRG_LABEL, color_palette[1], 1)
    add_trace_to_all(fig, plot_df, sml_col, row, col, SML_LABEL, color_palette[2], 2, opacity=0.9)
    if midweek is not None and not smooth_indexing:
        add_provisional_index(fig, df, midweek, (comms_col, lrg_col, sml_col),
                              vc.LEG_LABELS_BY_SLOT, row, col, color_palette)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )
    fig.update_yaxes(
        title="Index",
        range=[0, 100],
        row=row, col=col,
        secondary_y=False,
        showgrid=True,
        zeroline=False,
        gridcolor=vc.GRID_COLOR,
        fixedrange=True
    )

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


def add_contracts_overlay(fig, alt_df, comms_col, lrg_col, sml_col, row, col,
                          color_palette, label, showlegend=True):
    """The same three index legs on the OTHER contract basis, dashed and tinted.

    Equity index futures only (cotmetrics.contracts): the solid lines are the basis the
    viewer chose, these are the other one, so a gap between a solid line and its dashed
    twin is exactly how much the full-size and micro contracts move that leg. One legend
    entry toggles all three, because the comparison is the unit, not any single leg.
    """
    group = f"{label.lower()} contracts"
    for i, (column, name) in enumerate(((comms_col, COMM_LABEL), (lrg_col, LRG_LABEL),
                                        (sml_col, SML_LABEL))):
        if column not in alt_df.columns:
            continue
        fig.add_trace(go.Scattergl(
            x=alt_df.index, y=alt_df[column],
            name=f"{label} contracts" if i == 0 else f"{name} ({label})",
            legendgroup=group, showlegend=showlegend and i == 0,
            hovertemplate=f"{name} ({label}): %{{y:.0f}}<extra></extra>",
            opacity=0.85,
            line=dict(color=lighten_hex(color_palette[i], vc.BASIS_OVERLAY_TINT),
                      width=1, dash=vc.BASIS_OVERLAY_DASH),
        ), row=row, col=col, secondary_y=False)
    return fig


def get_basis_overlay_plot(fig, df_raw, df_norm, value_col, row, col, color_palette,
                           y_title, y_range=None, zero_line=False):
    """Draw one series on both positioning bases with the gap between them shaded.

    The comparison is what carries the information here, so this deliberately plots the
    Commercials leg only. Six lines (three groups x two bases) would bury the very
    divergence the view exists to show, and the band could not be drawn at all.

    Both bases must already share a scale — a 0-100 index, a z-score, a correlation. Net
    positions cannot use this view: raw is contracts and normalized is a fraction of OI,
    so the two would need separate axes and the shaded gap would be meaningless.
    """
    is_first = (row == 1 and col == 1)

    # Band first so both lines draw over it. `fill='tonexty'` fills against the trace
    # added immediately before, so the invisible raw baseline has to come first.
    fig.add_trace(go.Scatter(
        x=df_raw.index, y=df_raw[value_col],
        mode='lines', line=dict(width=0),
        hoverinfo='skip', showlegend=False, legendgroup="basis divergence",
    ), row=row, col=col, secondary_y=False)
    fig.add_trace(go.Scatter(
        x=df_norm.index, y=df_norm[value_col],
        mode='lines', line=dict(width=0),
        fill='tonexty', fillcolor=hex_to_rgba(color_palette[0], vc.BASIS_DIVERGENCE_ALPHA),
        hoverinfo='skip', showlegend=is_first, legendgroup="basis divergence",
        name="Divergence",
    ), row=row, col=col, secondary_y=False)

    # Both lines are Commercials, so the normalized one is a lighter tint of the
    # Commercials color rather than another palette slot (palette[1]/[2] are
    # Non-Commercial and Non-Reportable). Dash carries the rest of the distinction.
    norm_color = lighten_hex(color_palette[0], vc.BASIS_OVERLAY_TINT)
    add_trace_to_all(fig, df_raw, value_col, row, col, f"{COMM_LABEL} (Raw)",
                     color_palette[0], 0, showlegend=is_first)
    add_trace_to_all(fig, df_norm, value_col, row, col, f"{COMM_LABEL} (% of OI)",
                     norm_color, 1, showlegend=is_first,
                     dash=vc.BASIS_OVERLAY_DASH)

    # No context series on a second axis. Open Interest, the denominator of the
    # transform this plot visualizes, used to ride there; it has a panel of its own now.
    fig.update_yaxes(
        title=y_title, row=row, col=col, secondary_y=False,
        range=y_range, showgrid=True, zeroline=False,
        gridcolor=vc.GRID_COLOR, fixedrange=True,
        rangemode="normal" if y_range is None else None,
    )
    if zero_line:
        fig.add_hline(y=0, line_width=1, line_color="rgba(255, 255, 255, 0.15)",
                      layer="below", row=row, col=col, secondary_y=False)
    return fig


def get_zscore_plot(fig, df, row, col, color_palette, show_price=True):
    # The raw/OI-normalized choice is resolved upstream in CotIndexer.get_symbols_data,
    # which is what these generic aliases carry. Do not re-select columns here.
    add_trace_to_all(fig, df, const.COMMS_ZSCORE, row, col, COMM_LABEL, color_palette[0], 0)
    add_trace_to_all(fig, df, const.LRG_ZSCORE, row, col, LRG_LABEL, color_palette[1], 1)
    add_trace_to_all(fig, df, const.SML_ZSCORE, row, col, SML_LABEL, color_palette[2], 2)
    add_trace_to_all(fig, df, const.OI_ZSCORE, row, col, "Open Interest", color_palette[4], 3, opacity=0.6)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )
    fig.update_yaxes(
        title="Std Dev",
        range=[-3, 3],
        row=row, col=col,
        secondary_y=False,
        showgrid=True,
        zeroline=True,
        gridcolor=vc.GRID_COLOR,
        fixedrange=True
    )

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


def get_momentum_plot(fig, df, row, col, color_palette, show_price=True):
    add_trace_to_all(fig, df, const.COMM_MOMENTUM, row, col, COMM_LABEL, color_palette[0], 0, is_bar=True, opacity=0.8)
    add_trace_to_all(fig, df, const.LRG_MOMENTUM, row, col, LRG_LABEL, color_palette[1], 1, is_bar=True, opacity=0.6)
    add_trace_to_all(fig, df, const.SML_MOMENTUM, row, col, SML_LABEL, color_palette[2], 2, is_bar=True, opacity=0.6)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )

    fig.update_yaxes(
        title="ROC",
        range=[-100, 100],
        row=row, col=col,
        secondary_y=False,
        showgrid=True,
        zeroline=False,
        gridcolor=vc.GRID_COLOR,
        fixedrange=True
    )

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


def get_cot_macd_subplot(fig, df, row, col, color_palette, show_price=True):
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )

    hist = df[const.COMM_MACD_HIST]
    prev_hist = hist.shift(1)
    STRONG_BULL = '#22c55e'  # Dark Green (Positive & Growing)
    WEAK_BULL   = '#bbf7d0'  # Light Green (Positive & Shrinking)
    STRONG_BEAR = '#ef4444'  # Dark Red (Negative & Falling/Growing stronger downward)
    WEAK_BEAR   = '#fecaca'  # Light Red (Negative & Rising/Weakening downward)

    conditions = [
        (hist >= 0) & (hist > prev_hist),   # Above zero and trending up
        (hist >= 0) & (hist <= prev_hist),  # Above zero but trending down
        (hist < 0) & (hist < prev_hist),    # Below zero and trending down
        (hist < 0) & (hist >= prev_hist)    # Below zero but trending up
    ]
    # Apply the mapping, defaulting to gray for the very first row
    choices = [STRONG_BULL, WEAK_BULL, STRONG_BEAR, WEAK_BEAR]
    hist_colors = np.select(conditions, choices, default='gray')

    # Add the Histogram (The Momentum Velocity)
    fig.add_trace(go.Bar(
        x=df.index,
        y=df[const.COMM_MACD_HIST],
        marker_color=hist_colors,
        name='MACD Hist',
        opacity=0.8,
        showlegend=False
    ), row=row, col=col)

    # Add the Fast MACD Line
    fig.add_trace(go.Scatter(
        x=df.index,
        y=df[const.COMM_MACD_LINE],
        mode='lines',
        line=dict(color='#3b82f6', width=2),
        name='MACD',
        showlegend=False
    ), row=row, col=col)

    # Add the Slow Signal Line
    fig.add_trace(go.Scatter(
        x=df.index,
        y=df[const.COMM_MACD_SIGNAL],
        mode='lines',
        line=dict(color='#f59e0b', width=2, dash='dot'),
        name='Signal Line',
        showlegend=False
    ), row=row, col=col)

    # Lock the zero-line so it's always perfectly visible
    fig.add_hline(
        y=0,
        line_dash="solid",
        line_color="rgba(255, 255, 255, 0.2)",
        line_width=1,
        row=row, col=col
    )

    # Apply dynamic range zooming to this specific subplot
    y_min = df[[const.COMM_MACD_LINE, const.COMM_MACD_SIGNAL, const.COMM_MACD_HIST]].min().min()
    y_max = df[[const.COMM_MACD_LINE, const.COMM_MACD_SIGNAL, const.COMM_MACD_HIST]].max().max()
    y_padding = (y_max - y_min) * 0.10

    fig.update_yaxes(
        title_text="Commercial Net Positioning MACD",
        range=[y_min - y_padding, y_max + y_padding],
        row=row, col=col,
        secondary_y=False,
        showgrid=False,
        zeroline=True,
        gridcolor=vc.EMPTY_COLOR,
        fixedrange = False
    )

    return fig


def get_oi_alignment_decorators(fig, df, target_subplots, color_palette, offset_pct=0, show_legend=True):
    if not target_subplots:
        return fig

    high_offset = 1 + offset_pct
    low_offset = 1 - offset_pct
    max_low_offset = 1 - (3 * offset_pct)
    max_high_offset = 1 + (3 * offset_pct)

    marker_size = 8
    larger_marker_size = 10
    small_marker_size = 5
    bullish_color = 'rgba(0, 255, 0, 1.0)'
    bearish_color = 'rgba(255, 0, 0, 1.0)'
    debug_color = color_palette[1]
    bullish_group = "bullish"
    bearish_group = "bearish"
    debug_group = "debug"

    if show_legend:
        add_legend_markers(fig, "Bull Trend", bullish_group, bullish_color, "triangle-up", marker_size)
        add_legend_markers(fig, "Bull Bottom", bullish_group, bullish_color, "asterisk-open", marker_size)
        add_legend_markers(fig, "Short Sqz", bullish_group, bullish_color, "bowtie", marker_size)
        add_legend_markers(fig, "Stealth Bull", bullish_group, bullish_color, "star", marker_size)
        add_legend_markers(fig, "Spec Bull Breakout", bullish_group, bullish_color, "square", marker_size-1)
        add_legend_markers(fig, "LW Macro Bull", bullish_group, bullish_color, "circle", marker_size-1)

        add_legend_markers(fig, "Bear Trend", bearish_group, bearish_color, "triangle-down", marker_size)
        add_legend_markers(fig, "Bear Top", bearish_group, bearish_color, "asterisk-open", marker_size)
        add_legend_markers(fig, "Exhaustion", bearish_group, bearish_color, "bowtie", marker_size)
        add_legend_markers(fig, "Capitulation", bearish_group, bearish_color, "star", marker_size)
        add_legend_markers(fig, "Comms Capitulation", bearish_group, bearish_color, "diamond", larger_marker_size)
        add_legend_markers(fig, "Spec Bear Breakdown", bearish_group, bearish_color, "square", marker_size-1)
        add_legend_markers(fig, "LW Macro Bear", bearish_group, bearish_color, "circle", marker_size-1)

        # TODO not sure if these should be displayed on the legend
        add_legend_markers(fig, "Comm Accum", debug_group, debug_color, "circle", small_marker_size)
        add_legend_markers(fig, "Comm New Accum", debug_group, debug_color, "star", marker_size)
        add_legend_markers(fig, "Short Covering", debug_group, debug_color, "diamond", marker_size)
        add_legend_markers(fig, "Multi Yr Extreme", debug_group, debug_color, "arrow-up", marker_size-1)
        add_legend_markers(fig, "Multi Yr Extreme", debug_group, debug_color, "arrow-down", marker_size-1)

    # =======================================================
    # PLOTLY TRACES RENDERED TO TARGET SUBPLOTS
    # =======================================================
    for r, c in target_subplots:
        bullish_trend_continuation_mask = (df[const.BULLISH_TREND_CONTINUING]).to_numpy()
        bullish_bottom_mask = (df[const.BULLISH_BOTTOM]).to_numpy()
        spec_driven_bull_breakout_mask = (df[const.SPEC_DRIVEN_BULL_BREAKOUT]).to_numpy()
        short_squeeze_mask = (df[const.SHORT_SQUEEZE]).to_numpy()
        stealth_bull_mask = (df[const.STEALTH_BULLISH_BOTTOM]).to_numpy()
        lw_macro_bull_setup_mask = (df[const.LW_MACRO_BULL_SETUP]).to_numpy()
        multi_year_bull_extreme_mask = (df[const.MULTI_YR_BULL_EXTREME]).to_numpy()

        bearish_trend_continuation_mask = (df[const.BEARISH_TREND_CONTINUING]).to_numpy()
        bearish_top_mask = (df[const.BEARISH_TOP]).to_numpy()
        exhaustion_mask = (df[const.EXHAUSTION]).to_numpy()
        capitulation_mask = (df[const.CAPITULATION]).to_numpy()
        spec_driven_bear_breakdown_mask = (df[const.SPEC_DRIVEN_BEAR_BREAKDOWN]).to_numpy()
        comms_capitulation_mask = (df[const.COMMS_CAPITULATION]).to_numpy()
        lw_macro_bear_setup_mask = (df[const.LW_MACRO_BEAR_SETUP]).to_numpy()
        multi_year_bear_extreme_mask = (df[const.MULTI_YR_BEAR_EXTREME]).to_numpy()

        comm_accumulation_mask = (df[const.COMMS_ACCUMULATION]).to_numpy()
        comm_new_accumulation_mask = (df[const.COMMS_NEW_ACCUMULATION]).to_numpy()
        short_covering_mask = (df[const.SHORT_COVERING]).to_numpy()

        fig.add_trace(go.Scatter(
            x=df.index[bullish_trend_continuation_mask],
            y=df[const.HIGH_PRICE][bullish_trend_continuation_mask] * high_offset,
            mode='markers', legendgroup=bullish_group, marker=dict(symbol='triangle-up', color=bullish_color, size=marker_size),
            showlegend=False, opacity=1, name="Bull Trend"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[bullish_bottom_mask],
            y=df[const.LOW_PRICE][bullish_bottom_mask] * low_offset,
            mode='markers', marker=dict(symbol='asterisk-open', color=bullish_color, size=marker_size),
            showlegend=False, legendgroup=bullish_group, opacity=1, name="Bull Bottom"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[spec_driven_bull_breakout_mask],
            y=df[const.HIGH_PRICE][spec_driven_bull_breakout_mask] * high_offset,
            mode='markers', marker=dict(symbol='square', color=bullish_color, size=marker_size-1),
            showlegend=False, legendgroup=bullish_group, opacity=1, name="Spec Bull Breakout"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[short_squeeze_mask],
            y=df[const.LOW_PRICE][short_squeeze_mask] * low_offset,
            mode='markers', marker=dict(symbol='bowtie', color=bullish_color, size=marker_size),
            showlegend=False, legendgroup=bullish_group, opacity=1, name="Short Sqz"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[stealth_bull_mask],
            y=df[const.HIGH_PRICE][stealth_bull_mask] * high_offset,
            mode='markers', marker=dict(symbol='star', color=bullish_color, size=marker_size),
            showlegend=False, legendgroup=bullish_group, opacity=1, name="Stealth Bull"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[lw_macro_bull_setup_mask],
            y=df[const.HIGH_PRICE][lw_macro_bull_setup_mask] * high_offset,
            mode='markers', marker=dict(symbol='circle', color=bullish_color, size=marker_size-1),
            showlegend=False, legendgroup=bullish_group, opacity=1, name="LW Macro Bull"),
            row=r, col=c, secondary_y=False
        )

        fig.add_trace(go.Scatter(
            x=df.index[comm_accumulation_mask],
            y=df[const.LOW_PRICE][comm_accumulation_mask] * max_low_offset,
            mode='markers', marker=dict(symbol='circle', color=debug_color, size=small_marker_size),
            showlegend=False, legendgroup=debug_group, opacity=1, name="Comm Accumulation"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[short_covering_mask],
            y=df[const.LOW_PRICE][short_covering_mask] * max_low_offset,
            mode='markers', marker=dict(symbol='diamond', color=debug_color, size=marker_size),
            showlegend=False, legendgroup=debug_group, opacity=1, name="Short Covering"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[comm_new_accumulation_mask],
            y=df[const.LOW_PRICE][comm_new_accumulation_mask] * max_low_offset,
            mode='markers', marker=dict(symbol='star', color=debug_color, size=marker_size),
            showlegend=False, legendgroup=debug_group, opacity=1, name="Comm New Accum"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[multi_year_bull_extreme_mask],
            y=df[const.HIGH_PRICE][multi_year_bull_extreme_mask] * max_high_offset,
            mode='markers', marker=dict(symbol='arrow-up', color=debug_color, size=marker_size-1),
            showlegend=False, legendgroup=debug_group, opacity=1, name="Multi Yr Extreme"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[multi_year_bear_extreme_mask],
            y=df[const.LOW_PRICE][multi_year_bear_extreme_mask] * max_low_offset,
            mode='markers', marker=dict(symbol='arrow-down', color=debug_color, size=marker_size-1),
            showlegend=False, legendgroup=debug_group, opacity=1, name="Multi Yr Extreme"),
            row=r, col=c, secondary_y=False
        )

        fig.add_trace(go.Scatter(
            x=df.index[bearish_trend_continuation_mask],
            y=df[const.LOW_PRICE][bearish_trend_continuation_mask] * low_offset,
            mode='markers', marker=dict(symbol='triangle-down', color=bearish_color, size=marker_size),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Bear Trend"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[bearish_top_mask],
            y=df[const.HIGH_PRICE][bearish_top_mask] * high_offset,
            mode='markers', marker=dict(symbol='asterisk-open', color=bearish_color, size=marker_size),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Bear Top"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[exhaustion_mask],
            y=df[const.HIGH_PRICE][exhaustion_mask] * high_offset,
            mode='markers', marker=dict(symbol='bowtie', color=bearish_color, size=marker_size),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Exhaustion"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[capitulation_mask],
            y=df[const.LOW_PRICE][capitulation_mask] * low_offset,
            mode='markers', marker=dict(symbol='star', color=bearish_color, size=marker_size-1),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Capitulation"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[comms_capitulation_mask],
            y=df[const.LOW_PRICE][comms_capitulation_mask] * low_offset,
            mode='markers', marker=dict(symbol='diamond', color=bearish_color, size=larger_marker_size),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Comms Capitulation"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[spec_driven_bear_breakdown_mask],
            y=df[const.LOW_PRICE][spec_driven_bear_breakdown_mask] * low_offset,
            mode='markers', marker=dict(symbol='square', color=bearish_color, size=marker_size-1),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="Spec Bear Breakdown"),
            row=r, col=c, secondary_y=False
        )
        fig.add_trace(go.Scatter(
            x=df.index[lw_macro_bear_setup_mask],
            y=df[const.LOW_PRICE][lw_macro_bear_setup_mask] * low_offset,
            mode='markers', marker=dict(symbol='circle', color=bearish_color, size=marker_size-1),
            showlegend=False, legendgroup=bearish_group, opacity=1, name="LW Macro Bear"),
            row=r, col=c, secondary_y=False
        )

    return fig


def get_lrg_sentiment_plot(fig, df, row, col, color_palette, show_price=True):
    add_trace_to_all(fig, df, const.LW_LRG_SENTIMENT, row, col, LRG_LABEL, color_palette[1], 0, showlegend=False)
    if show_price:
        add_price_overlay(fig, df, row, col, color_palette)
        fig.update_yaxes(
            title="$",
            row=row, col=col,
            showgrid=False,
            zeroline=False,
            gridcolor=vc.EMPTY_COLOR,
            secondary_y=True,
            fixedrange=True
        )
    fig.add_hline(y=const.LW_LRG_SENTIMENT_MAX_THRESHOLD, line_dash="dot", line_color='red', opacity=0.4, row=row, col=col)
    fig.add_hline(y=const.LW_LRG_SENTIMENT_MIN_THRESHOLD, line_dash="dot", line_color='green', opacity=0.5, row=row, col=col)
    fig.update_yaxes(
        title="Non-Commercial Sentiment",
        row=row, col=col,
        showgrid=False,
        zeroline=False,
        gridcolor=vc.EMPTY_COLOR,
        secondary_y=False,
        fixedrange=True
    )
    fig.add_hrect(y0=0, y1=const.LW_LRG_SENTIMENT_MIN_THRESHOLD, fillcolor="green", opacity=0.05, line_width=0, row=row, col=col)
    fig.add_hrect(y0=const.LW_LRG_SENTIMENT_MAX_THRESHOLD, y1=100, fillcolor="red", opacity=0.07, line_width=0, row=row, col=col)

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, show_price)
    return fig


def get_price_plot(fig, df, row, col, color_palette, price_scale='linear'):
    # Candlesticks render through Plotly's box machinery, which, unlike scatter,
    # does NOT skip NaN rows: every priceless COT week (history predating the
    # price series, or a bar the store lacks) becomes an invalid SVG path and a
    # console error per candle. Draw only the rows that can form a candle.
    ohlc_cols = [const.OPEN_PRICE, const.HIGH_PRICE, const.LOW_PRICE, const.CLOSING_PRICE]
    candles = df.loc[df[ohlc_cols].notna().all(axis=1)]
    fig.add_trace(
        go.Candlestick(
            x=candles.index,
            open=candles[const.OPEN_PRICE],
            high=candles[const.HIGH_PRICE],
            low=candles[const.LOW_PRICE],
            close=candles[const.CLOSING_PRICE],
            name="Price Candles",
            whiskerwidth=0.2,
            line=dict(width=1.5),
            increasing=dict(
                fillcolor='rgba(0, 200, 100, 0.5)',
                line=dict(width=2, color='rgba(0, 200, 100, 0.5)')
            ),
            decreasing=dict(
                fillcolor='rgba(255, 100, 100, 0.5)',
                line=dict(width=2, color='rgba(255, 100, 100, 0.5)')
            ),
            showlegend=False,
        ),
        row=row,
        col=col,
        secondary_y=False
    )

    # --- Dynamic Tick Formatting ---
    # Determine the appropriate decimal precision based on how large the price is
    max_price = df[const.CLOSING_PRICE].max()
    if price_scale == "log":
        if max_price < 5:
            tick_fmt = ",.4f"  # 4 decimals for Currencies (e.g., 1.0850)
        elif max_price < 100:
            tick_fmt = ",.2f"  # 2 decimals for mid-priced assets (e.g., 75.50)
        else:
            tick_fmt = ",.0f"  # 0 decimals for large assets like Gold/Indices (e.g., 2,050)
    else:
        tick_fmt = None

    fig.update_yaxes(
        title="$",
        type=price_scale,
        row=row, col=col,
        showgrid=False,
        zeroline=False,
        gridcolor=vc.EMPTY_COLOR,
        secondary_y=False,
        nticks=3,
        tickformat=tick_fmt,
        autorange=True,
        rangemode="normal",  # Prevents the axis from forcing a 0 baseline
        fixedrange=False,   # Allows user zooming
    )

    showlegend = row == 1 and col == 1
    fig = update_legend(fig, showlegend, color_palette, True)
    fig.update_layout(xaxis_rangeslider_visible=False)
    return fig


def add_legend_markers(fig, name, group, color, symbol, size):
    fig.add_trace(go.Scatter(
        x=[None],
        y=[None],
        mode='markers',
        marker=dict(symbol=symbol, color=color, size=size),
        legendgroup=group,
        opacity=1,
        name=name
    ))
    return fig


def add_trend_regime_highlighting(fig, df, ma, uptrend_mask, downtrend_mask, target_subplots):
    """
    Highly optimized background shader that also plots the trend-defining moving average.
    Groups contiguous True values in a boolean mask to draw the minimum possible
    number of shapes, preventing Plotly frontend lag.
    """

    # ---------------------------------------------------------
    # 1. Process Uptrends
    # ---------------------------------------------------------
    # 1. Process Uptrends
    # ---------------------------------------------------------
    up_segments = []
    up_regime_id = (uptrend_mask != uptrend_mask.shift()).cumsum()
    for _, block in df[uptrend_mask].groupby(up_regime_id[uptrend_mask].values):
        if block.index[0] != block.index[-1]:
            up_segments.append((block.index[0], block.index[-1]))

    fast_add_vrects(fig, up_segments, "rgba(0, 255, 0, 0.05)", [(r, c) for r, c, _ in target_subplots])

    # ---------------------------------------------------------
    # 2. Process Downtrends
    # ---------------------------------------------------------
    down_segments = []
    down_regime_id = (downtrend_mask != downtrend_mask.shift()).cumsum()
    for _, block in df[downtrend_mask].groupby(down_regime_id[downtrend_mask].values):
        if block.index[0] != block.index[-1]:
            down_segments.append((block.index[0], block.index[-1]))

    fast_add_vrects(fig, down_segments, "rgba(255, 0, 0, 0.05)", [(r, c) for r, c, _ in target_subplots])

    # ---------------------------------------------------------
    # 3. Plot the Moving Average
    # ---------------------------------------------------------
    for r, c, is_secondary in target_subplots:
        fig.add_trace(go.Scatter(
            x=ma.index,
            y=ma,
            mode='lines',
            line=dict(
                color=vc.SOLARIZED_DARK_BASE00,
                width=1.25,
                dash='dot',
            ),
            zorder=4,
            name='MA',
            showlegend=False,                      # Keeps the legend clean
            hoverinfo='skip'                       # Prevents the tooltip from getting cluttered
        ),
         secondary_y=is_secondary,
         row=r, col=c)

    return fig


def get_setup_highlighting(fig, df, comm_col_str, lrg_col_str, sml_col_str, model, row, col, is_equity, max_length_weeks=520):
    """Loop through the data to find 'Extreme' clusters

    `model` is a models.PositioningModel: it supplies the band *and* the leg set
    together, so a chart drawn on one basis cannot be shaded with another's rule.
    """
    if model is None or row is None:
        return fig

    df_slice = df.iloc[-max_length_weeks:]
    comms = df_slice[comm_col_str]
    large = df_slice[lrg_col_str]
    small = df_slice[sml_col_str]
    dates = df_slice.index

    green_mask, red_mask, _, _ = model.setup_masks(comms, large, small, is_equity)

    # Ensure none of the values are nan
    valid_mask = comms.notna() & large.notna() & small.notna()
    green_mask &= valid_mask
    red_mask &= valid_mask

    # Get the integer row numbers where conditions are True (ignoring the 0th index to allow i-1)
    green_indices = np.where(green_mask)[0]
    red_indices = np.where(red_mask)[0]

    def _add_vrects(indices, fillcolor):
        if len(indices) == 0:
            return

        # Group contiguous indices
        segments = []
        start = indices[0]
        prev = indices[0]

        for i in indices[1:]:
            if i == prev + 1:
                prev = i
            else:
                segments.append((start, prev))
                start = i
                prev = i
        segments.append((start, prev))

        date_segments = []
        for start_idx, end_idx in segments:
            safe_start = start_idx - 1 if start_idx > 0 else 0
            if safe_start < end_idx:
                date_segments.append((dates[safe_start], dates[end_idx]))

        fast_add_vrects(fig, date_segments, fillcolor, [(row, col)])

    _add_vrects(green_indices, "rgba(0, 255, 0, 0.15)")
    _add_vrects(red_indices, "rgba(255, 0, 0, 0.15)")

    return fig
