"""Panels for the Disaggregated / TFF category page.

The rest of the app draws exactly three trader legs, and the machinery reflects that:
`plot_registry.PlotCtx` carries fixed three-tuples and most builders in `plot_traces`
read `const.COMM/LARGE/SMALL` internally. The Disaggregated and TFF reports have five
categories each, so these panels take an N-length series list instead. That is why
they live here rather than as more functions in `plot_traces`, and why this module
keeps its own small spec table instead of adding ids to `plot_registry`: `PlotSpec`'s
basis/overlay/decorate fields would all be permanently dead for these, and `_SPECS` is
the shared vocabulary for four pages that persist plot ids per session.

Store-free by construction. Everything imported here is either pure colour/geometry
maths or a constants module, so the page's builders can be unit-tested under CI's empty
COTDATA_STORE. `tests/test_category_traces.py` pins that property directly, because it
is the thing that makes the rest of those tests possible.
"""

import math
from collections import namedtuple

import cotmetrics.categories as categories
import cotmetrics.constants as const
import numpy as np
import pandas as pd
import plotly.graph_objects as go

import viz_constants as vc
from components.plot_colors import (
    color_separation,
    darken_hex,
    hex_to_rgba,
    lighten_hex,
    relative_luminance,
)
from components.plot_layout import visible_weeks
from components.plot_traces import (
    PRICE_OVERLAY_VISIBILITY,
    add_legend_lines,
    add_trace_to_all,
    format_net,
)

# One drawable category: the cotmetrics spec (which knows the column names), plus the
# presentation the palette resolved for it. `band` says whether a net panel shades
# under this category (vc.CATEGORY_BAND_KEYS).
CategorySeries = namedtuple("CategorySeries", "spec key label color dash band",
                            defaults=(True,))


def category_series(report, selected_keys, palette, frame=None):
    """Resolve the selected categories to (columns, colour, dash), in report order.

    `selected_keys` of None means all. `frame`, when given, filters to the categories
    that frame actually carries, so a market missing a category renders four panels
    rather than raising on the fifth.
    """
    slot_map = vc.CATEGORY_PALETTE_MAP[report]
    band_keys = vc.CATEGORY_BAND_KEYS.get(report)
    specs = (categories.present_categories(frame, report) if frame is not None
             else categories.categories_for(report))

    out = []
    for spec in specs:
        if selected_keys is not None and spec.key not in selected_keys:
            continue
        slot, is_sibling = _resolve_slot(slot_map[spec.key], palette)
        base = slot if isinstance(slot, str) else palette[slot]
        out.append(CategorySeries(
            spec=spec,
            key=spec.key,
            label=spec.label,
            color=sibling_color(base) if is_sibling else base,
            # Siblings also differ in dash. Colour alone is not a reliable
            # distinction on a busy panel at 1px line width.
            dash=vc.CATEGORY_TINT_DASH if is_sibling else None,
            band=band_keys is None or spec.key in band_keys,
        ))
    return out


def _resolve_slot(entry, palette):
    """A CATEGORY_PALETTE_MAP entry, with the accent slot's one fallback applied.

    The accent slot is distinct from its own palette's other five, not from the fixed
    Asset Manager orange, so a palette whose accent is an orange hands the category
    back to the sibling it had before. See the note above CATEGORY_ACCENT_SLOT.
    """
    slot, _ = entry
    if slot == vc.CATEGORY_ACCENT_SLOT and color_separation(
            palette[slot], vc.CATEGORY_FIXED_ORANGE
    ) < vc.CATEGORY_ACCENT_MIN_SEPARATION:
        return vc.CATEGORY_ACCENT_FALLBACK
    return entry


def sibling_color(base):
    """The second colour on a palette slot: lighter, or darker when already bright.

    Direction is chosen by luminance rather than fixed, because a single direction
    fails on the shipped palettes. See the note above CATEGORY_TINT_LIGHTEN.
    """
    if relative_luminance(base) > vc.CATEGORY_BRIGHT_LUMINANCE:
        return darken_hex(base, vc.CATEGORY_TINT_DARKEN)
    return lighten_hex(base, vc.CATEGORY_TINT_LIGHTEN)


def _legend(fig, series, showlegend, palette, show_price, show_oi=False):
    if not showlegend:
        return fig
    for s in series:
        add_legend_lines(fig, s.label, s.color)
    if show_price:
        # Off at first paint, matching the overlay it toggles; see
        # plot_traces.PRICE_OVERLAY_VISIBILITY. Only the overlay views reach this,
        # never the facet one, where price is a row of its own and no legend is
        # drawn at all.
        add_legend_lines(fig, "Price", palette[vc.CATEGORY_PRICE_SLOT],
                         visible=PRICE_OVERLAY_VISIBILITY)
    if show_oi:
        add_legend_lines(fig, "Open Interest", palette[vc.CATEGORY_OI_SLOT])
    return fig


def ensure_price_legend_entry(fig, palette):
    """Give the overlay figure a Price entry if any panel actually drew one.

    One panel draws the legend for the whole stack (the first), and that panel
    suppresses its OWN Price entry when open interest has taken its second axis,
    which is right for the panel and wrong for the figure: a stack led by Net
    Positions drew price overlays on every later panel and no entry for them.

    That was invisible while the overlays drew themselves, costing only the ability
    to switch them off. With price off by default it would strand them: hidden, and
    with nothing in the legend to click. Derived from the traces on the figure rather
    than from re-deriving which panel draws what, because the figure is the thing
    that has to be consistent.
    """
    drawn = entry = False
    for t in fig.data:
        if t.name != "Price":
            continue
        if t.x is not None and len(t.x) and t.x[0] is None:
            entry = True
        else:
            drawn = True
    if drawn and not entry:
        add_legend_lines(fig, "Price", palette[vc.CATEGORY_PRICE_SLOT],
                         visible=PRICE_OVERLAY_VISIBILITY)
    return fig


def _price_overlay(fig, df, row, col, palette, zorder):
    if const.CLOSING_PRICE not in df.columns:
        return fig
    add_trace_to_all(fig, df, const.CLOSING_PRICE, row, col, "Price",
                     palette[vc.CATEGORY_PRICE_SLOT], zorder,
                     secondary=True, opacity=0.6,
                     visible=PRICE_OVERLAY_VISIBILITY)
    fig.update_yaxes(title="$", row=row, col=col, showgrid=False, zeroline=False,
                     gridcolor=vc.EMPTY_COLOR, secondary_y=True, fixedrange=True,
                     range=_fit_range(df, [const.CLOSING_PRICE]))
    return fig


def _primary_axis(fig, row, col, title, zeroline=False, y_range=None):
    fig.update_yaxes(title=title, row=row, col=col, zeroline=zeroline,
                     zerolinecolor=vc.GRID_COLOR, gridcolor=vc.GRID_COLOR,
                     secondary_y=False, fixedrange=True, range=y_range)
    return fig


# Fraction of the span left as breathing room above and below the data, matching the
# legacy Net Positions panel.
_Y_PAD = 0.10


def _fit_range(df, cols, include_zero=False, negate=()):
    """Fit an axis to the window the chart opens on, not to all of history.

    Plotly autoranges y over every point in the trace, but `get_update_xaxes_for_plots`
    opens the chart on the last `visible_weeks()` only. On a market whose history dwarfs
    its recent range the visible data then occupies a sliver of the axis: measured over
    the 42-market universe, the worst spreading panel used 7% of its axis and the worst
    trader-count panel 26%. The clientside autoscale fixes this on the first pan or
    zoom, but nothing fires it on the initial render, which is the view most people
    look at and never touch. This is the same reason `get_net_pos_plot` computes its
    own range from a visible slice.

    `include_zero` keeps the zero reference on screen for panels that draw a zero line.
    `negate` names columns drawn flipped below the axis (gross shorts).
    """
    cols = [c for c in cols if c in df.columns]
    if not cols:
        return None
    window = df.iloc[max(0, len(df) - visible_weeks()):]

    lows, highs = [], []
    for c in cols:
        lo, hi = window[c].min(), window[c].max()
        if pd.isna(lo) or pd.isna(hi):
            continue
        if c in negate:
            lo, hi = -hi, -lo
        lows.append(lo)
        highs.append(hi)
    if not lows:
        return None

    lo, hi = min(lows), max(highs)
    non_negative = lo >= 0
    if include_zero:
        lo, hi = min(lo, 0), max(hi, 0)
    span = hi - lo
    if span == 0:
        # A flat series still needs a visible band. Scale it to the series' own
        # magnitude, since a fixed floor would swamp a percent or z-score panel.
        span = abs(hi) * _Y_PAD or 1.0
    low = lo - span * _Y_PAD
    # Do not pad a count or a contract total into negative territory: trader counts
    # and spreading cannot go below zero, so an axis that does is claiming something
    # the data never says.
    if non_negative:
        low = max(low, 0)
    return [low, hi + span * _Y_PAD]


def net_bands(index, values):
    """Geometry for the banded fill under a set of net-position lines.

    On each side of zero, the space from one line out to the next is one band, and it
    belongs to the OUTER line: zero to the innermost long is that category's, from
    there to the next long is the next category's, and so on, mirrored for the shorts.
    Every patch of the panel therefore carries exactly one colour, where filling each
    line to zero would blend wherever two categories sit on the same side.

    A band's thickness is how far a category reaches beyond the next one in, NOT its
    size; the line's height is still the value.

    `values` is (weeks, categories), NaN read as flat. Returns `(x, lower, upper)`:
    `x` a DatetimeIndex and the other two (points, categories, 2) arrays, the last axis
    being the long side then the short side. A category off a side has lower == upper
    == 0 there.

    The points are the weekly dates PLUS every instant two lines (or a line and zero)
    cross between reports, found by linear interpolation. Between consecutive points
    the ordering of the lines is constant, so straight segments fill exactly. Computing
    the bands on the weekly dates alone leaves a wedge at each crossing, because the
    band changes owner part-way through the week and the fill cannot follow it.

    A crossing where two lines trade places is emitted TWICE, at the same instant: once
    with the ownership that held up to it and once with the ownership that holds after.
    The band edges are discontinuous there (the line that was outer had its lower edge
    on the other line, and an instant later has it on zero), and one point cannot say
    both. With a single point each edge ran straight from its last weekly value to its
    new one, which left a dark triangle under the crossing and blended the two colours
    beside it: visible on Corn in early 2025, where Swap Dealers and Managed Money
    traded places five times in six weeks. A crossing of zero needs no second point,
    since both sides read zero there, and is emitted once.
    """
    v = np.nan_to_num(np.asarray(values, dtype=float))
    # Pinned to nanoseconds: the store hands back a coarser unit, and reading its
    # integers back as nanoseconds would put every band in January 1970.
    t = pd.DatetimeIndex(index).as_unit("ns").asi8.astype(float)
    n, m = v.shape
    if n == 0 or m == 0:
        return pd.DatetimeIndex([]), np.zeros((0, m, 2)), np.zeros((0, m, 2))

    def bands(at, ordering):
        """Band edges for the values `at`, owned as the lines are ordered in `ordering`."""
        lo, up = np.zeros((m, 2)), np.zeros((m, 2))
        rank = np.arange(m)
        for side, sign in enumerate((1.0, -1.0)):
            u = np.clip(at * sign, 0, None)             # this side's magnitudes, others 0
            o = np.clip(ordering * sign, 0, None)
            for i in range(m):
                if o[i] <= 0:
                    continue                            # not on this side here
                # The next line in: the largest magnitude below mine. Ties go to the
                # lower index, so two coincident lines give one zero-thickness band
                # rather than two overlapping ones.
                inside = (o < o[i]) | ((o == o[i]) & (rank < i))
                inside[i] = False
                lo[i, side] = (u[inside].max() if inside.any() else 0.0) * sign
                up[i, side] = u[i] * sign
        return lo, up

    if n == 1:
        lo, up = bands(v[0], v[0])
        return pd.to_datetime(t.astype("int64")), lo[None], up[None]

    # Zero is a line too: a category crossing it changes side.
    z = np.column_stack([v, np.zeros(n)])
    upper_pairs = np.triu_indices(m + 1, k=1)
    times, lowers, uppers = [], [], []
    for k in range(n - 1):
        a, b = z[k], z[k + 1]
        d0 = (a[:, None] - a[None, :])[upper_pairs]
        d1 = (b[:, None] - b[None, :])[upper_pairs]
        cross = d0 * d1 < 0
        fracs = np.unique(np.concatenate(
            ([0.0, 1.0], d0[cross] / (d0[cross] - d1[cross]))))
        # One stretch of constant ordering per pair of consecutive instants. Both its
        # ends are emitted with the ordering of its own interior.
        for f0, f1 in zip(fracs[:-1], fracs[1:]):
            v0 = a[:m] + (b - a)[:m] * f0
            v1 = a[:m] + (b - a)[:m] * f1
            ordering = (v0 + v1) / 2
            for frac, at in ((f0, v0), (f1, v1)):
                lo, up = bands(at, ordering)
                times.append(t[k] + (t[k + 1] - t[k]) * frac)
                lowers.append(lo)
                uppers.append(up)
    x = np.array(times)
    lower, upper = np.array(lowers), np.array(uppers)

    # Every interior instant was emitted by the stretch before it and the one after.
    # Keep the pair only where they disagree, which is where two lines traded places.
    keep = np.ones(len(x), dtype=bool)
    same = ((x[1:] == x[:-1]) & (lower[1:] == lower[:-1]).all(axis=(1, 2))
            & (upper[1:] == upper[:-1]).all(axis=(1, 2)))
    keep[1:] = ~same
    return pd.to_datetime(x[keep].astype("int64")), lower[keep], upper[keep]


def _add_net_bands(fig, df, series, columns, row, col):
    """Draw net_bands under the lines. Must run before the lines are added.

    SVG traces, not the WebGL the rest of the page uses: `fill="tonexty"` between two
    Scattergl traces drew nothing here (checked in the running app, with and without a
    visible edge). The cost is that the category lines of a banded panel must be SVG
    too, or they would sit on the WebGL canvas underneath these fills; `_draw` does
    that.
    """
    if not columns:
        return fig
    x, lower, upper = net_bands(df.index, df[[c for _, c in columns]].to_numpy())
    for i, (s, _) in enumerate(columns):
        for side in (0, 1):
            if not upper[:, i, side].any():
                continue    # never on this side: no traces rather than two flat ones
            shared = dict(x=x, mode="lines", line=dict(width=0), name=s.label,
                          legendgroup=s.label.lower(), showlegend=False,
                          hoverinfo="skip")
            # `tonexty` fills to the trace immediately before, so the pair stays adjacent.
            fig.add_trace(go.Scatter(y=lower[:, i, side], **shared),
                          row=row, col=col, secondary_y=False)
            fig.add_trace(go.Scatter(
                y=upper[:, i, side], fill="tonexty",
                fillcolor=hex_to_rgba(s.color, vc.CATEGORY_BAND_ALPHA), **shared),
                row=row, col=col, secondary_y=False)
    return fig


# Categories per line of the latest-print readout.
READOUT_PER_LINE = 3


# What each category IS, after the CFTC's explanatory notes for the two reports. The
# names say less than they seem to: "Other Reportable" is a different population in
# each report, and a Swap Dealer's position is its clients' position seen in a mirror.
# Keyed by report because the two reports share two keys and no traders.
CATEGORY_NOTES = {
    categories.REPORT_TFF: {
        "dealer": "Banks and securities dealers, the sell side. They make markets "
                  "and hedge client business,<br>so their position is mostly the "
                  "other side of what clients want.",
        "asset_manager": "Pension funds, insurers, endowments, mutual funds and "
                         "their managers. Institutional<br>money, often holding "
                         "futures in place of the asset or hedging what it owns.",
        "leveraged": "Hedge funds, CTAs and other money managers, including prop "
                     "desks trading for them.<br>Directional bets, but also "
                     "arbitrage against cash, so a short is not always a view.",
        "other_reportable": "Corporate treasuries, central banks, smaller banks, "
                            "mortgage originators and credit<br>unions: reportable "
                            "traders hedging business risk who fit none of the above.",
        "nonreportable": "Everyone below the reporting threshold, as one residual. "
                         "No trader counts and no<br>spreading leg, because the "
                         "CFTC never sees who they are.",
    },
    categories.REPORT_DISAGG: {
        "producer_merchant": "Producers, merchants, processors and users of the "
                             "physical commodity, hedging the<br>business. Usually "
                             "net short, because they own or will own the goods.",
        "swap": "Dealers in commodity swaps, hedging their swap book in futures. "
                "The position mirrors<br>their clients, who may be index investors, "
                "speculators or commercial hedgers.",
        "managed_money": "CTAs, commodity pool operators and funds trading for "
                         "clients. The speculative money<br>most people mean by "
                         '"the specs", and mostly trend following.',
        "other_reportable": "Every other reportable trader: not a producer, swap "
                            "dealer or managed fund. A<br>different population from "
                            "the financial report's category of the same name.",
        "nonreportable": "Everyone below the reporting threshold, as one residual. "
                         "No trader counts and no<br>spreading leg, because the "
                         "CFTC never sees who they are.",
    },
}


# Plotly's hover text has no list markup, so a bullet is a character and an indent.
GUIDE_BULLET = "&nbsp;&nbsp;&nbsp;\u2022 "


def report_of(series):
    """Which report a set of series came from, read off the specs themselves.

    The two reports share two category keys, so a key alone does not say; the spec
    object does.
    """
    for report in categories.REPORT_CHOICES:
        specs = categories.categories_for(report)
        if series and all(any(s.spec is known for known in specs) for s in series):
            return report
    return None


def _pct(value):
    """Signed whole percent; a value that rounds to nothing prints without a sign."""
    return "0%" if round(value) == 0 else f"{value:+.0f}%"


def category_guide(df, series):
    """Hover text for the readout: what each category is, and how it sits HERE.

    Each entry opens with the category's name, in its line's colour, and the CFTC's
    definition, the same for every market. Bulleted under it is this market's own
    record (`categories.category_profile`), which is the half that does not carry: Asset Managers are habitually short one
    currency and never short another, and the name does not say which. Without a
    profile (a short history) the definitions stand alone.
    """
    report = report_of(series)
    if report is None:
        return None
    notes = CATEGORY_NOTES[report]
    profile = categories.category_profile(df, report)
    described = profile["categories"] if profile else {}
    lines = []
    for s in series:
        # The name in its line's colour, so the entry is found by the colour the
        # reader is already looking at on the panel.
        lines.append(f'<b><span style="color:{s.color}">{s.label}</span></b>: '
                     f"{notes.get(s.spec.key, '')}")
        p = described.get(s.spec.key)
        if p:
            above = max(p["latest_rank"] - 1 / profile["weeks"], 0)
            lines += [GUIDE_BULLET + text for text in (
                f"Net long {p['long_share']:.0%} of weeks in this market",
                f"Typically {_pct(p['median_pct_oi'])} of open interest, usual range "
                f"{_pct(p['low_pct_oi'])} to {_pct(p['high_pct_oi'])}",
                f"Now {_pct(p['latest_pct_oi'])}, higher than {above:.0%} of weeks",
            )]
    if profile:
        labels = {spec.key: spec.label for spec in categories.categories_for(report)}
        tail = f"This market, {profile['weeks']:,} reports since {profile['start']:%Y-%m}."
        if profile["opposed"]:
            a, b, corr = profile["opposed"]
            tail += (f" Week to week, {labels[a]} and {labels[b]} trade against "
                     f"each other most ({corr:+.2f}).")
        lines.append(tail)
        lines.append("Counts, not a forecast: extremes come in clusters, and nothing "
                     "here says what price did next.")
    return "<br>".join(lines)


def open_interest_less_spread(df, series):
    """Open interest with every reportable category's spread positions taken out.

    Each category's spread is counted once on the long side and once on the short, as
    open interest itself is, so the subtraction is like for like: what is left is the
    outright long (equally, short) contracts, non-reportables included. None when the
    frame carries no spread column at all, so a caller draws nothing instead of a
    second copy of the total. A category whose spread is missing for a week counts
    as zero that week, the way the report prints it.
    """
    columns = [categories.spread_col(s.spec) for s in series]
    columns = [c for c in columns if c in df.columns]
    if not columns or const.OPEN_INTEREST not in df.columns:
        return None
    return df[const.OPEN_INTEREST] - df[columns].fillna(0).sum(axis=1)


def add_latest_net_readout(fig, df, series, row, col, column_fn=categories.net_col,
                           whole=True):
    """Each category's name and latest net print, in the panel's top-left corner.

    The category twin of plot_traces._add_latest_net_readout, and for the same reason:
    on a stack page the legend is figure-wide, so five category entries there would sit
    beside toggles for panels that draw none of them. Here the names live on the one
    panel they describe, each in its line's colour, which is also what keys the lines
    once the legend no longer does.

    Printed as whole contracts. A stitched market (a big contract plus its mini at a
    fraction) carries fractional nets, and format_net reads a non-integer as a share
    of open interest and prints three decimals. Broken over two lines past three
    categories: five on one line run off a narrow panel.

    `column_fn` and `whole=False` are for the share-of-open-interest basis
    (`get_category_net_share_plot`), where the print IS a fraction and rounding it to
    a whole contract would print every category as zero.
    """
    if df.empty or not series:
        return fig
    latest = df.iloc[-1]
    parts = []
    for s in series:
        column = column_fn(s.spec)
        value = latest[column] if column in df.columns else None
        if whole and value is not None and not pd.isna(value):
            value = round(float(value))
        parts.append(f'<span style="color:{s.color}">{s.label} {format_net(value)}</span>')
    gap = "&nbsp;&nbsp;"
    text = gap.join(parts) if len(parts) <= READOUT_PER_LINE else "<br>".join(
        gap.join(parts[i:i + READOUT_PER_LINE])
        for i in range(0, len(parts), READOUT_PER_LINE))
    fig.add_annotation(
        row=row, col=col, xref="x domain", yref="y domain", x=0.01, y=0.98,
        xanchor="left", yanchor="top", showarrow=False, align="left",
        text=text, font=dict(size=10),
        # Hovering the names explains them: what each category is, and how it has
        # sat in this market, which is the part that differs from market to market.
        hovertext=category_guide(df, series),
        hoverlabel=dict(bgcolor="#0e1116", bordercolor=vc.GRID_COLOR,
                        font=dict(color=vc.HOVER_TEXT_COLOR, size=12)),
        captureevents=True,
        name="category_net_latest_readout")
    return fig


# How a net panel shades under its lines. Both are for signed series on a zero line.
FILL_BANDS = "bands"    # overlay: the space between lines, see net_bands
FILL_ZERO = "zero"      # small multiples: each row's one line, shaded to zero


def _draw(fig, df, series, column_fn, row, col, palette, *, show_price, showlegend,
          y_title, zeroline=True, y_range=None, show_oi=False, fit=True,
          fill=None):
    """The shape every line panel shares: one line per category, then the chrome.

    `column_fn(spec)` names the column to draw, so the panels below differ only in
    which column family they ask for and how the axis is labelled. Categories are
    drawn on lines rather than the grouped bars the legacy Net Positions panel uses:
    five bar series over a multi-year window collapses into noise, where five lines
    stay separable.

    `fill` shades under the lines, for net positions only (signed, on a zero line).
    FILL_BANDS shades the space between lines sharing an axis (see `net_bands`), for
    the categories whose `band` is set: all of them, or a report's headline pair.
    FILL_ZERO shades each line to zero, which is right only when the lines do not
    share an axis, since overlapping shades blend: that is the small-multiples row,
    where the shading makes the side a category is on readable at a glance. Both use
    one strength, so a category looks the same in either layout.
    """
    if fill == FILL_BANDS:
        _add_net_bands(fig, df, series,
                       [(s, column_fn(s.spec)) for s in series
                        if s.band and column_fn(s.spec) in df.columns], row, col)
    columns = []
    for z, s in enumerate(series):
        column = column_fn(s.spec)
        if column in df.columns:
            columns.append(column)
            add_trace_to_all(fig, df, column, row, col, s.label, s.color, z,
                             dash=s.dash, gl=not fill)
            if fill == FILL_ZERO:
                # On the line's own trace rather than a second one, so a faceted cell
                # still holds exactly one series.
                fig.data[-1].update(fill="tozeroy", fillcolor=hex_to_rgba(
                    s.color, vc.CATEGORY_BAND_ALPHA))
    if show_oi and const.OPEN_INTEREST in df.columns:
        add_trace_to_all(fig, df, const.OPEN_INTEREST, row, col, "Open Interest",
                         palette[vc.CATEGORY_OI_SLOT], len(series), secondary=True)
        fig.update_yaxes(title="OI", row=row, col=col, showgrid=False, zeroline=False,
                         gridcolor=vc.EMPTY_COLOR, secondary_y=True, fixedrange=True,
                         range=_fit_range(df, [const.OPEN_INTEREST]))
    elif show_price:
        _price_overlay(fig, df, row, col, palette, len(series))

    if y_range is None and fit:
        # Zero stays on screen only where the panel draws a zero line to reference it.
        # Forcing it onto a trader-count or spreading axis is what wastes the space.
        y_range = _fit_range(df, columns, include_zero=zeroline)
    _primary_axis(fig, row, col, y_title, zeroline=zeroline, y_range=y_range)
    return _legend(fig, series, showlegend, palette, show_price and not show_oi,
                   show_oi=show_oi)


# --- panels ---------------------------------------------------------------------

def get_category_net_pos_plot(fig, df, series, lookback_header, row, col, palette,
                              show_price=True, showlegend=True, show_oi=True,
                              y_range=None, fill=FILL_BANDS):
    """Net contracts per category, with open interest on the secondary axis.

    Open interest rather than price here: net position is denominated in contracts,
    so the question the panel invites is "large relative to what?", and OI is the
    denominator. The percent-of-OI panel answers it directly.

    `show_oi` is off in small multiples, where open interest gets its own row instead
    of a second scale. `fill` is FILL_ZERO there: the banded fill separates categories
    that share an axis, and a faceted row holds one.
    """
    return _draw(fig, df, series, categories.net_col, row, col, palette,
                 show_price=show_price, showlegend=showlegend,
                 y_title="net contracts", show_oi=show_oi, y_range=y_range,
                 fill=fill)


def share_col(spec):
    """The column `share_frame` adds for a category: net as a fraction of open interest."""
    return spec.prefix + " Net / OI"


def share_frame(df, series):
    """`df` plus each category's net as a FRACTION of open interest.

    cotmetrics carries the share as a percent (`categories.pct_oi_col`), which is what
    the Categories page's own "Net % of OI" panel draws. The legacy panels' OI-normalized
    basis is a fraction (COMM_NET_NORM and friends, axis "net / OI"), so a category
    panel stacked under one of those has to be on that scale or the two read a
    hundredfold apart. Derived here rather than asked of cotmetrics: it is the same
    number in another unit, and a second stored column would be a second thing to keep
    in step.
    """
    out = df.copy()
    for s in series:
        column = categories.pct_oi_col(s.spec)
        if column in df.columns:
            out[share_col(s.spec)] = df[column] / 100.0
    return out


def get_category_net_share_plot(fig, df, series, lookback_header, row, col, palette,
                                show_price=True, showlegend=True, fill=FILL_BANDS):
    """Net position as a fraction of open interest: Net Positions on the OI-norm basis.

    `df` must come from `share_frame`. The same quantity as `get_category_pct_oi_plot`
    on the scale the legacy OI-normalized net panel uses; see `share_frame` for why
    both exist.
    """
    return _draw(fig, df, series, share_col, row, col, palette,
                 show_price=show_price, showlegend=showlegend, y_title="net / OI",
                 fill=fill)


def get_category_pct_oi_plot(fig, df, series, lookback_header, row, col, palette,
                             show_price=True, showlegend=True, fill=FILL_BANDS):
    """Net position as a percent of open interest, the size-invariant view."""
    return _draw(fig, df, series, categories.pct_oi_col, row, col, palette,
                 show_price=show_price, showlegend=showlegend, y_title="% of OI",
                 fill=fill)


def get_category_index_plot(fig, df, series, lookback_header, row, col, palette,
                            show_price=True, showlegend=True):
    """0-100 positioning index per category.

    No threshold bands. The legacy index panel shades a setup gate, but the gate is a
    three-leg model calibrated on the legacy series, so drawing its lines here would
    assert a signal this page deliberately does not compute.
    """
    return _draw(fig, df, series,
                 lambda spec: categories.index_col(spec, lookback_header),
                 row, col, palette, show_price=show_price, showlegend=showlegend,
                 y_title="index", zeroline=False, y_range=[0, 100])


def get_category_zscore_plot(fig, df, series, lookback_header, row, col, palette,
                             show_price=True, showlegend=True):
    return _draw(fig, df, series,
                 lambda spec: categories.zscore_col(spec, lookback_header),
                 row, col, palette, show_price=show_price, showlegend=showlegend,
                 y_title="z-score")


def get_category_momentum_plot(fig, df, series, lookback_header, row, col, palette,
                               show_price=True, showlegend=True):
    return _draw(fig, df, series,
                 lambda spec: categories.momentum_col(spec, lookback_header),
                 row, col, palette, show_price=show_price, showlegend=showlegend,
                 y_title="index pts")


def get_category_long_short_plot(fig, df, series, lookback_header, row, col, palette,
                                 show_price=True, showlegend=True, y_range=None):
    """Gross long above the axis, gross short below it, one colour per category.

    Net position hides a category that doubled both sides. This is the panel that
    shows it. Shorts are negated for display only, so the axis reads as one scale;
    the underlying column is a positive contract count.
    """
    longs, shorts = [], []
    for z, s in enumerate(series):
        long_c = categories.long_col(s.spec)
        short_c = categories.short_col(s.spec)
        if long_c in df.columns:
            longs.append(long_c)
            add_trace_to_all(fig, df, long_c, row, col, s.label, s.color, z * 2,
                             dash=s.dash)
        if short_c in df.columns:
            shorts.append(short_c)
            flipped = df[[short_c]].copy()
            flipped[short_c] = -flipped[short_c]
            add_trace_to_all(fig, flipped, short_c, row, col, s.label, s.color,
                             z * 2 + 1, dash="dot")

    # Zero is the axis of symmetry here, so it is always in range: shorts are drawn
    # below it and longs above.
    _primary_axis(fig, row, col, "long / short", zeroline=True,
                  y_range=y_range or _fit_range(df, longs + shorts, include_zero=True,
                                                negate=set(shorts)))
    if show_price:
        _price_overlay(fig, df, row, col, palette, len(series) * 2)
    return _legend(fig, series, showlegend, palette, show_price)


def get_category_spread_plot(fig, df, series, lookback_header, row, col, palette,
                             show_price=True, showlegend=True):
    """Spreading contracts, for the categories the CFTC reports them for.

    Producer/Merchant has no spreading leg (an offsetting hedge is reported net) and
    neither does Non-Reportable, so those categories are simply absent here rather
    than drawn flat at zero.
    """
    drawn = [s for s in series if categories.spread_col(s.spec) in df.columns]
    return _draw(fig, df, drawn, categories.spread_col, row, col, palette,
                 show_price=show_price, showlegend=showlegend,
                 y_title="spreading", zeroline=False)


def get_category_traders_plot(fig, df, series, lookback_header, row, col, palette,
                              show_price=False, showlegend=True, y_range=None):
    """Reporting trader counts, long solid and short dotted.

    The CFTC suppresses a count where it would identify a trader, writing "." which
    arrives as a gap here rather than a zero. Non-Reportable has no counts at all by
    definition, so it does not appear.
    """
    columns = []
    for z, s in enumerate(series):
        for column, dash in ((categories.traders_long_col(s.spec), s.dash),
                             (categories.traders_short_col(s.spec), "dot")):
            if column in df.columns:
                columns.append(column)
                add_trace_to_all(fig, df, column, row, col, s.label, s.color, z,
                                 dash=dash)
    # No include_zero: counts never approach zero, so anchoring the axis there is
    # what left this panel using a quarter of its height.
    _primary_axis(fig, row, col, "traders", zeroline=False,
                  y_range=y_range or _fit_range(df, columns))
    drawn = [s for s in series
             if categories.traders_long_col(s.spec) in df.columns]
    return _legend(fig, drawn, showlegend, palette, False)


def get_category_momentum_columns(fig, df, series, lookback_header, row, col, palette,
                                  show_price=False, showlegend=True, y_range=None):
    """The index change as diverging columns: teal above zero, orange below.

    A change is a signed quantity, and a line makes the reader recover the sign from
    position against a baseline they have to find first. A column anchored on zero
    states it. This is the small-multiples form only: one row carries one category, so
    the bars never occlude each other. In overlay mode five bar series would, which is
    why that path stays on lines.

    Colour here encodes polarity rather than identity, so it does not come from the
    category palette. See CATEGORY_DIVERGING_UP.
    """
    cols = [categories.momentum_col(s.spec, lookback_header) for s in series]
    cols = [c for c in cols if c in df.columns]
    for column in cols:
        values = df[column]
        fig.add_trace(go.Bar(
            x=df.index,
            y=values,
            name=column,
            showlegend=False,
            marker_color=[vc.CATEGORY_DIVERGING_DOWN if (v is not None and v < 0)
                          else vc.CATEGORY_DIVERGING_UP for v in values],
            marker_line_width=0,
        ), row=row, col=col)

    _primary_axis(fig, row, col, "index pts", zeroline=True,
                  y_range=y_range or _fit_range(df, cols, include_zero=True))
    return fig


# --- the page's plot vocabulary --------------------------------------------------
# id -> (label, builder, when the cell needs a secondary y-axis)
#
# Same three-way distinction plot_registry draws, and for the same reason: Net
# Positions puts Open Interest on the secondary axis whether or not price is shown,
# so a boolean would drop its axis the moment price was switched off.
SECONDARY_NEVER = "never"
SECONDARY_WITH_PRICE = "price"
SECONDARY_ALWAYS = "always"

CATEGORY_SPECS = {
    "net_pos": ("Net Positions", get_category_net_pos_plot, SECONDARY_ALWAYS),
    "pct_oi": ("Net % of OI", get_category_pct_oi_plot, SECONDARY_WITH_PRICE),
    "index": ("Positioning Index", get_category_index_plot, SECONDARY_WITH_PRICE),
    "zscore": ("Z-Score", get_category_zscore_plot, SECONDARY_WITH_PRICE),
    "momentum": (vc.MOMENTUM_LABEL, get_category_momentum_plot, SECONDARY_WITH_PRICE),
    "long_short": ("Gross Long / Short", get_category_long_short_plot, SECONDARY_WITH_PRICE),
    "spread": ("Spreading", get_category_spread_plot, SECONDARY_WITH_PRICE),
    "traders": ("Trader Counts", get_category_traders_plot, SECONDARY_NEVER),
}

DEFAULT_PLOTS = ["net_pos", "index"]

# Which columns each panel draws, and whether its axis must keep zero in view. Used to
# compute ONE y-scale per panel across every category, so faceted rows stay comparable:
# a small multiple whose rows each carry their own scale is a lie by omission, since
# equal-looking wiggles then mean different magnitudes.
#
# id -> (columns(spec, header) -> list, include_zero, negated columns(spec, header))
_PANEL_COLUMNS = {
    "net_pos": (lambda s, h: [categories.net_col(s)], True, None),
    "pct_oi": (lambda s, h: [categories.pct_oi_col(s)], True, None),
    "index": (lambda s, h: [categories.index_col(s, h)], False, None),
    "zscore": (lambda s, h: [categories.zscore_col(s, h)], True, None),
    "momentum": (lambda s, h: [categories.momentum_col(s, h)], True, None),
    "long_short": (lambda s, h: [categories.long_col(s), categories.short_col(s)],
                   True, lambda s, h: [categories.short_col(s)]),
    "spread": (lambda s, h: [categories.spread_col(s)], False, None),
    "traders": (lambda s, h: [categories.traders_long_col(s),
                              categories.traders_short_col(s)], False, None),
}

# In small multiples each row holds one series, so a change reads better as a column
# anchored on zero than as a line. Overlay keeps the line form, where five bar series
# would occlude one another.
_FACET_BUILDERS = {
    "momentum": get_category_momentum_columns,
}


def shared_range(df, plot_id, series, lookback_header):
    """One y-scale for a panel across every faceted category."""
    if plot_id == "index":
        return [0, 100]
    cols_fn, include_zero, negate_fn = _PANEL_COLUMNS[plot_id]
    cols, negate = [], set()
    for s in series:
        cols.extend(cols_fn(s.spec, lookback_header))
        if negate_fn:
            negate.update(negate_fn(s.spec, lookback_header))
    return _fit_range(df, cols, include_zero=include_zero, negate=negate)


def labels_for(plot_ids=None):
    ids = plot_ids if plot_ids is not None else list(CATEGORY_SPECS)
    return {i: CATEGORY_SPECS[i][0] for i in ids if i in CATEGORY_SPECS}


def sanitize_selection(selected):
    """Drop ids this page does not offer, falling back to the default pair.

    The picker persists per session, so a value saved before a panel was renamed can
    outlive it.
    """
    kept = [p for p in (selected or []) if p in CATEGORY_SPECS]
    return kept or list(DEFAULT_PLOTS)


def uses_secondary_y(plot_id, show_price):
    mode = CATEGORY_SPECS[plot_id][2]
    if mode == SECONDARY_ALWAYS:
        return True
    return mode == SECONDARY_WITH_PRICE and show_price


def subplot_specs(selected, show_price, num_cols):
    """make_subplots `specs` grid: which cells need a secondary y-axis."""
    rows = max(1, math.ceil(len(selected) / num_cols))
    grid = []
    for r in range(rows):
        row = []
        for c in range(num_cols):
            i = r * num_cols + c
            secondary = (i < len(selected)
                         and uses_secondary_y(selected[i], show_price))
            row.append({"secondary_y": secondary})
        grid.append(row)
    return grid


def build_panel(plot_id, fig, df, series, lookback_header, row, col, palette,
                show_price=True, showlegend=True, y_range=None, facet=False):
    """Dispatch one panel by id. The page never calls a builder directly."""
    builder = (_FACET_BUILDERS.get(plot_id) if facet else None) \
        or CATEGORY_SPECS[plot_id][1]
    accepts = builder.__code__.co_varnames[:builder.__code__.co_argcount]
    kwargs = dict(show_price=show_price, showlegend=showlegend)
    # Only some builders take an explicit range; the rest fit their own.
    if y_range is not None and "y_range" in accepts:
        kwargs["y_range"] = y_range
    # Open interest rides a secondary axis in overlay; in facets it gets its own row.
    if facet and "show_oi" in accepts:
        kwargs["show_oi"] = False
    # The banded fill separates categories sharing an axis; a faceted row holds one,
    # so it is shaded to its own zero line instead.
    if facet and "fill" in accepts:
        kwargs["fill"] = FILL_ZERO
    return builder(fig, df, series, lookback_header, row, col, palette, **kwargs) or fig


# --- small multiples --------------------------------------------------------------

def facet_context_rows(plots, show_price):
    """The non-category rows: price, and open interest when Net Positions is shown.

    Both are context for the categories rather than categories themselves, and in the
    overlay view both ride a second y-axis. Two scales on one plot align arbitrarily,
    which invents a correlation the data does not contain, so here each gets its own
    row against the same x. Faceting has already produced the row structure, so this
    costs nothing.
    """
    rows = []
    if show_price:
        rows.append(("price", const.CLOSING_PRICE, "Price", vc.CATEGORY_PRICE_SLOT))
    if "net_pos" in plots:
        rows.append(("oi", const.OPEN_INTEREST, "Open Interest", vc.CATEGORY_OI_SLOT))
    return rows


def facet_shape(plots, series, show_price):
    """Grid shape for the faceted view: a row per category, a column per panel."""
    rows = len(series) + len(facet_context_rows(plots, show_price))
    return max(1, rows), max(1, len(plots))


def facet_titles(plots, series, show_price):
    """Panel names on the top row only; every other cell is unlabelled.

    Category identity rides on the y-axis title of the first column instead, so it is
    stated once per row rather than repeated in every cell.
    """
    rows, cols = facet_shape(plots, series, show_price)
    titles = []
    for r in range(rows):
        for c in range(cols):
            titles.append(labels_for(plots).get(plots[c], "") if r == 0 else "")
    return titles


def facet_specs(plots, series, show_price):
    rows, cols = facet_shape(plots, series, show_price)
    return [[{"secondary_y": False} for _ in range(cols)] for _ in range(rows)]


def build_facet_figure(fig, df, series, plots, lookback_header, palette,
                       show_price=True):
    """One category per row, one panel per column, one y-scale per column.

    This is the answer to five series crossing each other on a single axis: reading one
    category stops being a tracing exercise, and the shared per-column scale keeps the
    rows honestly comparable. It also makes colour non-load-bearing, since every row
    carries its own label, which is the relief the palette checks ask for on the two
    shipped palettes whose lightened siblings sit near the chroma floor.
    """
    _, cols = facet_shape(plots, series, show_price)

    def label_axis(text, r, c):
        fig.update_yaxes(title_text=text if c == 1 else "", row=r, col=c,
                         title_font=dict(size=9, color=vc.TEXT_COLOR))

    for c, plot_id in enumerate(plots, start=1):
        y_range = shared_range(df, plot_id, series, lookback_header)
        for r, s in enumerate(series, start=1):
            build_panel(plot_id, fig, df, [s], lookback_header, r, c, palette,
                        show_price=False, showlegend=False, y_range=y_range,
                        facet=True)
            # Row identity, stated once, in text rather than by colour alone.
            label_axis(s.label, r, c)

    for i, (_, column, label, slot) in enumerate(
            facet_context_rows(plots, show_price)):
        if column not in df.columns:
            continue
        r = len(series) + 1 + i
        for c in range(1, cols + 1):
            add_trace_to_all(fig, df, column, r, c, label, palette[slot], 0,
                             opacity=0.9)
            fig.update_yaxes(row=r, col=c, gridcolor=vc.GRID_COLOR, zeroline=False,
                             fixedrange=True, range=_fit_range(df, [column]))
            label_axis(label, r, c)
    return fig
