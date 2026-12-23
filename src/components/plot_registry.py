"""One place that knows what a plot *is*.

A plot used to be described by five parallel structures scattered across four pages:
a label in the page's `AVAILABLE_PLOTS`, a membership test in a `has_secondary` list,
a branch in an `if/elif` dispatch chain, a flag in `viz_constants.BASIS_AWARE_PLOTS`,
and an entry in `plot_helpers.BASIS_OVERLAY_SPEC`. Nothing tied them together, so
adding or removing one panel meant finding all five in every page that offered it.
Retiring the Structural Synthesis panel took edits in six files and still left a
stale column definition behind on the Heatmap.

`viz_constants.BASIS_AWARE_PLOTS` already made this argument for one of the five
facts: it lives away from the pages because "a plot that counts as basis-aware on one
of them but not another is a bug waiting to happen." This module finishes that thought
for the rest.

What lives here is a plot's *identity and capability*: its label, how to draw it, and
what it can do (secondary axis, basis awareness, overlay). What deliberately does NOT
live here is each page's **basis-resolution policy**, because those genuinely differ.
OI Alignment and Graphs apply one page-wide model to every panel; Analysis offers
per-panel variants (`index_oinorm`, `index_both`); Aggregation has no basis concept at
all and draws from a frame aggregated across assets. A page resolves which frame a
panel should draw from and hands it over in `PlotCtx.df`.

The builders in `plot_helpers` are visually tuned and have no automated coverage, so
nothing here rewrites them. Each spec holds a thin adapter that unpacks a `PlotCtx`
and calls the existing function unchanged. That is also why the builders' mismatched
signatures are not a problem: `get_max_pain_plot` takes an asset name and no frame at
all, and the adapter absorbs that difference instead of the caller.
"""

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

import cotmetrics.constants as const

import viz_constants as vc


def _helpers():
    """`plot_helpers`, imported on first draw rather than at module load.

    `plot_helpers` pulls in `cotmetrics.indexer`, which builds its singleton at import
    time and raises if the data store is empty. Most of this module is metadata that
    page layout code reads without drawing anything, and tests read without a store at
    all, so the plotting stack is deferred until a builder actually runs.
    """
    import components.plot_helpers as helpers
    return helpers


# The generic alias columns CotIndexer.get_symbols_data puts on every frame. They are
# already resolved for lookback and basis, so a panel never re-selects by basis here.
IDX_COLS = (const.COMMS_IDX, const.LRG_IDX, const.SML_IDX)


@dataclass
class PlotCtx:
    """Everything a builder might need, assembled by the page.

    The page owns basis resolution, so `df` is already the frame this panel should
    draw. `df_norm` is only for the overlay, which is the one panel type that needs
    both bases at once.
    """
    fig: object
    row: int
    col: int
    palette: list
    df: object = None
    df_norm: object = None
    show_price: bool = True
    asset: str = None
    model: object = None
    # Net-position column triple, basis-resolved by the page. Aggregation passes the
    # raw constants directly because its frame carries no aliases.
    net_cols: Tuple[str, str, str] = (const.COMM_NET, const.LARGE_NET, const.SMALL_NET)
    idx_cols: Tuple[str, str, str] = IDX_COLS
    y_title: str = "net position"
    # Lookback in weeks for the Net Positions range band, resolved by the page from
    # the lookback control (`controls.lookback_weeks`). None draws no band.
    range_weeks: Optional[int] = None
    price_scale: str = "linear"
    showlegend: bool = True
    setup_comms_only: bool = False
    smooth_indexing: bool = False
    # CotIndexer.get_commercial_flow_data for this asset, set by the page on a
    # raw-basis index panel only (the flow is in contracts). None draws the panel
    # exactly as before.
    flow: object = None
    # `(frame, series)` for the category_net panel: CotIndexer.get_category_data for
    # this asset and category_traces.category_series over it. Set by the page, since
    # which report a market has is a store question. None draws an empty-state note.
    category: object = None
    # The index panel on the OTHER contract basis, for equity index futures with two
    # (cotmetrics.contracts), and the basis's label ("Combined"). Set by the page;
    # None everywhere else draws the panel exactly as before.
    alt_df: object = None
    alt_label: str = None
    # CotIndexer.get_midweek_levels for this asset (`controls.midweek_levels`), set
    # by the page for the MIDWEEK_LEVEL_PLOTS panels only: the Monday snapshots the
    # weekly frame leaves out, drawn as marks on the weekly series. None draws the
    # panel exactly as before.
    midweek: object = None
    # CotIndexer.get_superseded_levels for this asset (`controls.superseded_levels`),
    # set by the page for the same panels: the reports this market's rows replaced,
    # which its index still counts on the latest view, so the range band counts them
    # too. None draws the band over the bars alone, as on the Friday view.
    superseded: object = None
    # CotIndexer.get_midweek_index for this asset on this panel's lookback and basis
    # (`controls.midweek_index`), set by the page for the index panel only. The
    # newest Monday snapshot is drawn as a hollow provisional point; the setup
    # shading never reads it. None draws the panel exactly as before.
    midweek_index: object = None


#: The panels that draw the mid-week snapshot: the ones that plot a RAW level (net
#: position in contracts, open interest, net position as a percent of open interest),
#: where a Monday reading can stand beside a weekly one with nothing recomputed.
#: Everything built from week-over-week changes or a rolling window of weekly rows
#: is left out on purpose: a Monday row fed to those changes what they measure. The
#: index panel has its own, provisional, point (`PlotCtx.midweek_index`).
MIDWEEK_LEVEL_PLOTS = ("net_pos", "open_interest", "oi_pct")


# When a panel needs a secondary y-axis.
#
# Not a boolean, because a panel can put a series on the secondary axis that has
# nothing to do with the price overlay: Max-Pain Premium draws Delta IV there, and
# keeps it where price is switched off. (Net Positions was the other such panel
# until Open Interest moved to a panel of its own.)
SECONDARY_NEVER = "never"
SECONDARY_WITH_PRICE = "price"
SECONDARY_ALWAYS = "always"


@dataclass(frozen=True)
class PlotSpec:
    id: str
    label: str
    build: Callable[[PlotCtx], object]
    secondary_y: str = SECONDARY_NEVER
    # Reads a level of net positioning, so dividing by open interest changes it.
    basis_aware: bool = False
    # (value_col, y_title, y_range, zero_line) for drawing both bases on one axis.
    overlay: Optional[tuple] = None
    # Why the basis control does not apply, shown in the UI next to a disabled control.
    invariant_note: Optional[str] = None
    # Draws from an asset name rather than a frame (the options curves).
    needs_asset: bool = False
    # Second pass after the traces land, e.g. shading setup clusters.
    decorate: Optional[Callable[[PlotCtx], object]] = None
    # How to read the panel, shown as a tooltip on its title (see the HINT table).
    hint: Optional[str] = None


# --- adapters -------------------------------------------------------------------
# Each one unpacks a ctx and calls the existing plot_helpers builder unchanged.

def _price(ctx):
    h = _helpers()
    return h.get_price_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                            ctx.price_scale)


def _oi_pct(ctx):
    h = _helpers()
    # The Net Positions column view on the percent columns; no price, no second axis.
    return h.get_open_interest_percent_plot(ctx.fig, ctx.df, ctx.row, ctx.col,
                                            ctx.palette, range_weeks=ctx.range_weeks,
                                            midweek=ctx.midweek,
                                            superseded=ctx.superseded)


def _net_pos(ctx):
    h = _helpers()
    # Always contracts, whatever the page's model: the share of open interest is the
    # oi_pct panel, drawn the same way, and the pair is only comparable if this one
    # does not move with the basis control.
    comm, lrg, sml = ctx.net_cols
    # No show_price: this panel draws no price, and no second axis at all.
    return h.get_net_pos_plot(ctx.fig, ctx.df, comm, lrg, sml, ctx.row, ctx.col,
                              ctx.palette, y_title=ctx.y_title,
                              range_weeks=ctx.range_weeks, midweek=ctx.midweek,
                              superseded=ctx.superseded)


def _open_interest(ctx):
    # Where the page hands over a category frame, the same panel also draws open
    # interest with the spread positions taken out. Only the Disaggregated and TFF
    # reports break spreading out for every reportable group, so it comes from there.
    less_spread = None
    if ctx.category:
        import components.category_traces as ct
        less_spread = ct.open_interest_less_spread(*ctx.category)
    return _helpers().get_open_interest_plot(ctx.fig, ctx.df, ctx.row, ctx.col,
                                             ctx.palette, less_spread=less_spread,
                                             midweek=ctx.midweek)


def _index(ctx):
    h = _helpers()
    comm, lrg, sml = ctx.idx_cols
    low = ctx.model.low if ctx.model else None
    high = ctx.model.high if ctx.model else None
    fig = h.get_index_plot(ctx.fig, ctx.df, comm, lrg, sml, ctx.row, ctx.col,
                           ctx.palette, low, high, ctx.show_price,
                           ctx.smooth_indexing, midweek=ctx.midweek_index)
    if ctx.alt_df is not None and ctx.alt_label:
        fig = h.add_contracts_overlay(fig, ctx.alt_df, comm, lrg, sml, ctx.row, ctx.col,
                                      ctx.palette, ctx.alt_label,
                                      showlegend=ctx.showlegend)
    if ctx.flow is not None:
        import components.flow_strip as fs
        fig = fs.add_flow_strip(fig, ctx.flow, ctx.row, ctx.col)
    return fig


def _setup_highlight(ctx):
    """Shade extreme clusters. Judged by the panel's own model, never a page-wide band."""
    if ctx.model is None:
        return ctx.fig
    h = _helpers()
    comm, lrg, sml = ctx.idx_cols
    return h.get_setup_highlighting(ctx.fig, ctx.df, comm, lrg, sml, ctx.model,
                                    ctx.row, ctx.col, ctx.setup_comms_only)


def _zscore(ctx):
    h = _helpers()
    return h.get_zscore_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                             ctx.show_price)


def _momentum(ctx):
    h = _helpers()
    return h.get_momentum_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                               ctx.show_price)


def _willco(ctx):
    h = _helpers()
    return h.get_willco_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                             ctx.show_price)


def _spearman(ctx):
    h = _helpers()
    return h.get_spearman_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                               ctx.show_price)


def _macd(ctx):
    h = _helpers()
    return h.get_cot_macd_subplot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                                  ctx.show_price)


def _lrg_sentiment(ctx):
    h = _helpers()
    return h.get_lrg_sentiment_plot(ctx.fig, ctx.df, ctx.row, ctx.col, ctx.palette,
                                    ctx.show_price)


def _max_pain(ctx):
    return _helpers().get_max_pain_plot(ctx.fig, ctx.asset, ctx.row, ctx.col)


def _max_pain_historical(ctx):
    h = _helpers()
    return h.get_max_pain_historical_plot(ctx.fig, ctx.asset, ctx.row, ctx.col,
                                          showlegend=ctx.showlegend)


# Shown in place of the category_net panel for a market in neither report.
NO_CATEGORY_REPORT_NOTE = "No Disaggregated or TFF report for this market"


def _category_net(ctx):
    """Net positions by Disaggregated / TFF category, the Categories page's own panel.

    The one panel here with more than three trader groups, so it does not go through
    `net_cols`: the page hands over the category frame and series on `ctx.category`,
    and the builder is category_traces' unchanged. One axis: no Open Interest and no
    price, both of which the stack already draws on panels of their own, and a second
    scale behind five lines and their bands is what made this panel hard to read.

    The categories are named on the panel, with their latest prints, rather than in
    the legend: the legend is figure-wide and this is the only panel that draws them.
    """
    if not ctx.category:
        ctx.fig.add_annotation(
            text=NO_CATEGORY_REPORT_NOTE, row=ctx.row, col=ctx.col,
            xref="x domain", yref="y domain", x=0.5, y=0.5, showarrow=False,
            font=dict(color=vc.BRIGHTER_TEXT_COLOR))
        return ctx.fig
    import components.category_traces as ct
    frame, series = ctx.category
    # The page's model picks the basis, as it does for the legacy Net Positions panel
    # above this one. The overlay ("Both") resolves to the raw model, so this panel
    # falls back to contracts there, like every panel that cannot draw two scales.
    if ctx.model is not None and ctx.model.basis == const.BASIS_OI_NORM:
        frame = ct.share_frame(frame, series)
        fig = ct.get_category_net_share_plot(
            ctx.fig, frame, series, None, ctx.row, ctx.col, ctx.palette,
            show_price=False, showlegend=False)
        return ct.add_latest_net_readout(fig, frame, series, ctx.row, ctx.col,
                                         column_fn=ct.share_col, whole=False)
    fig = ct.get_category_net_pos_plot(
        ctx.fig, frame, series, None, ctx.row, ctx.col, ctx.palette,
        show_price=False, showlegend=False, show_oi=False)
    return ct.add_latest_net_readout(fig, frame, series, ctx.row, ctx.col)


# How to read each panel, shown as a tooltip on its subplot title. Written as
# <br>-separated sentences: Plotly annotation hovertext renders a limited HTML subset
# and ignores newlines. Each one names the marks the builder actually draws (bands,
# shading, secondary axis) rather than describing the metric in the abstract, so a
# change to a builder's bands is a change to its hint too.

def _hint(*lines):
    return "<br>".join(("<b>How to read this panel</b>",) + lines)


PRICE_OI_ALIGNMENT_HINT = _hint(
    "Weekly price candles with the tape-reading markers from the Guide page.",
    "Bullish markers (bottoms, squeezes, stealth accumulation) sit below price;",
    "bearish ones (tops, exhaustion, capitulation) sit above it. See the legend.",
    "With the Price Delta overlay on, a green / red background marks weeks that",
    "closed up / down against the prior week.",
    "COT is a leading macro indicator, not a timing tool: wait for price to",
    "confirm a marker before acting on it.",
)

PRICE_CANDLES_HINT = _hint(
    "Weekly price candles.",
    "Shaded weeks are setup clusters: the positioning model's index band is met",
    "(green bullish, red bearish), judged by that panel's own model.",
    "COT is a leading macro indicator, not a timing tool: commercials can be early",
    "by weeks, so wait for price to confirm before acting.",
)

MACD_HINT = _hint(
    "MACD (12 / 26 / 9 week EMAs) applied to Commercial net position, not price.",
    "MACD line vs Signal line; the histogram is the gap between them.",
    "MACD crossing above Signal: commercials accelerating their buying, which",
    "leads price bottoms. Crossing below leads tops.",
    "Zero line: whether the fast average is above or below the slow one.",
)

WILLCO_HINT = _hint(
    "Commercial net position as a share of open interest, indexed 0-100 over",
    "the lookback (100 = most long of the window, 0 = most short).",
    "Above 80 (green band): accumulation. Below 20 (red band): distribution.",
    "Already divided by open interest, so the basis control does not apply.",
)

INDEX_HINT = _hint(
    "Each group's net position scaled 0-100 over the lookback:",
    "100 = most long of the window, 0 = most short.",
    "Commercials are contrarian. Commercials near 100 with speculators near 0",
    "is the classic buy setup; the mirror image is the sell setup.",
    "Raw uses net contracts; % of OI divides by open interest first.",
    "COT leads price, often by weeks: wait for price confirmation.",
    "One reading a week. From Wednesday to Friday the last one is Monday's",
    "positions, and Friday's report replaces it. The window still counts every",
    "report inside the lookback, so a high or low set on a Monday stays in the",
    "range until it ages out. The menu under the site title shows the Friday",
    "reports only, scored one report a week.",
)

MOMENTUM_HINT = _hint(
    "Bars: each group's positioning index now minus its value 6 weeks ago.",
    "A large positive Commercial bar during a price dip is aggressive dip-buying;",
    "a large negative one into a rally is selling into strength.",
    "Speculator bars usually point the other way, since the groups net to zero.",
)

ZSCORE_HINT = _hint(
    "Each group's net position as standard deviations from its mean over the",
    "lookback, with open interest on the same scale (axis clipped to +/-3).",
    "Beyond +/-2 is an extreme; +/-1 is moderate.",
    "The Open Interest line says whether the extreme is forming on rising or",
    "falling participation.",
)

SPEARMAN_HINT = _hint(
    "Rolling rank correlation (-1 to +1) between the weekly close and each",
    "group's net position, over the selected lookback.",
    "Commercials normally run negative because they sell into strength.",
    "Green shading: regime-shift signal, the commercial correlation breaking",
    "toward positive faster than its trailing norm while commercial",
    "positioning momentum is positive. Red shading: the same break while",
    "commercial momentum is flat or negative.",
)

NET_POS_HINT = _hint(
    "Each group's net position: long minus short, always in contracts.",
    "Net Position % of OI is the same view as a share of the market.",
    "Zero line: net flat.",
    "The three groups sum to zero by construction, so a commercial net long is",
    "the speculators' net short.",
    "Shaded band: the commercial rolling range over the lookback, the same window",
    "the COT index is scored on. A bar at the band's top edge is index 100, at",
    "its bottom edge index 0. Top-left: each group's latest print.",
    "One bar a week, from its newest report. A light tick on a bar is where that",
    "group stood on the Monday of the same week. The index counts those Mondays",
    "too, and so does the band.",
)

CATEGORY_NET_HINT = _hint(
    "Net position (long minus short contracts) of each trader category in the",
    "Disaggregated report (physical commodities) or the Traders in Financial",
    "Futures report (financials). A market is in one or the other.",
    "Follows the model control: contracts on the raw basis, a fraction of open",
    "interest on the % of OI basis.",
    "Zero line: net flat.",
    "Top-left: each category in its line's colour, with its latest print.",
    "Shading: on each side of zero, the space from one line out to the next takes",
    "the outer line's colour. A band's thickness is how far that category reaches",
    "beyond the next one in, not its size; the line's height is the value.",
    "These categories split the same open interest as the three legacy groups,",
    "differently, so the two panels do not add up line for line.",
)

OPEN_INTEREST_HINT = _hint(
    "Total open interest: every contract outstanding, long and short counted once.",
    "It is the denominator behind the % of OI panels. Rising with price means new",
    "money is entering the move; falling means positions are being closed.",
    "On a panel of its own rather than a second axis behind another panel's marks.",
    "The dotted line, where the market has a Disaggregated or TFF report, is the",
    "same total without spread positions (one trader long one month and short",
    "another). Spreads swell at every roll, so a jump in the solid line that the",
    "dotted line does not follow is rolling, not new positions.",
    "One point a week, from its newest report. A light tick is open interest on",
    "the Monday of that week.",
)

OI_PCT_HINT = _hint(
    "Each group's net position divided by total open interest, in %.",
    "Drawn like Net Positions, which stays in contracts, so the two compare:",
    "50k contracts net long is a lot in a 100k-OI market and little in a 1M one.",
    "A record in contracts that is ordinary here is a bigger market, not a",
    "bigger bet.",
    "Shaded band: the commercial rolling range over the lookback, in %.",
    "Already divided by open interest, so the basis control does not apply.",
    "Ticks are the Monday snapshot, as on Net Positions: that day's net position",
    "over that day's open interest.",
)

LRG_SENTIMENT_HINT = _hint(
    "Williams' LATE (Large Trader) index: Non-Commercial net position scaled",
    "0-100 over a fixed 15-week window, not the lookback control.",
    "Contrarian. At or above 80 (red band): funds crowded long late in an",
    "advance. At or below 20 (green band): crowded short.",
)

# Each curve sums, over every open call and put on the nearest usable expiry, the
# payout the option holder would collect if the underlying settled at the x-axis
# price (cotmetrics.options_data.calculate_intrinsic_curve).
MAX_PAIN_HINT = _hint(
    "Each curve is one day's options chain (last 7 days; darker blue = more recent).",
    "x: a simulated settlement price. y: what every open call and put would pay out",
    "in total at that price, so a low point is where option holders get the least.",
    "Yellow star: the latest max-pain strike, the settlement price where holders",
    "collectively lose the most and writers pay the least. Smaller yellow dots:",
    "the same strike on earlier days, fading with age.",
    "Red vertical line: the current underlying price (latest day).",
    "Dashed lines: payout at the current price vs at max pain; the arrow is the gap.",
    "Reading: a large gap means the market is far from where writers want it to",
    "settle, so watch for price drifting toward the star into expiry.",
    "Quoted on the ETF named in the title, which may be a proxy for the future,",
    "on its nearest open standard monthly expiry.",
)

MAX_PAIN_HISTORICAL_HINT = _hint(
    "Bars: how far the underlying closed above (+) or below (-) that day's",
    "max-pain strike, in %.",
    "Line (right axis): delta IV, the extra payout at the current price versus",
    "at max pain. A large delta is pressure toward the strike into expiry.",
    "Each snapshot is taken on the nearest open standard monthly expiry (the",
    "chain that carries the open interest), so the series rolls once a month;",
    "a jump on a roll is an expiry change, not positioning drift. The title names",
    "only the latest expiry. Snapshots before 2026-09-18 used the nearest weekly.",
)


def apply_title_hints(fig, plot_ids):
    """Attach each panel's reading hint to its subplot title, as a hover tooltip.

    make_subplots stores subplot titles as layout annotations, one per non-empty
    title in order, so the i-th panel's title is the i-th annotation. Pages build
    the figure with a title for every panel, which is what lets this match by
    position instead of by text. Annotations are the one Plotly object that carries
    a hover tooltip without a trace, which is why the hint rides on the title rather
    than on a dummy scatter. Panels without a hint are left untouched; the marker is
    appended to the title so the reader knows there is something to hover.
    """
    annotations = list(fig.layout.annotations)
    for i, plot_id in enumerate(plot_ids):
        spec = REGISTRY.get(plot_id)
        if spec is None or spec.hint is None or i >= len(annotations):
            continue
        ann = annotations[i]
        if HINT_MARKER in (ann.text or ""):
            continue
        ann.text = f"{ann.text} {HINT_MARKER}"
        ann.hovertext = spec.hint
        ann.hoverlabel = dict(bgcolor="#0e1116", bordercolor=vc.GRID_COLOR,
                              font=dict(color=vc.HOVER_TEXT_COLOR, size=12))
    return fig


# The affordance that a title has a tooltip. Dimmed so it reads as chrome, not
# as part of the panel name.
HINT_MARKER = '<span style="color:#8a8f98;font-size:12px">\u24d8</span>'


# --- the registry ---------------------------------------------------------------

_SPECS = [
    # Both price panels draw the same candles. They stay separate ids because they do
    # not behave the same: OI Alignment overlays its decorators on the price panel and
    # keeps it on a single axis, while Analysis puts price on a secondary axis and
    # shades setup clusters. Session-persisted selections also already use both names.
    PlotSpec("oi_alignment", "OI Alignment", _price, hint=PRICE_OI_ALIGNMENT_HINT),
    PlotSpec("price_candles", "Price (Candles)", _price,
             secondary_y=SECONDARY_WITH_PRICE, decorate=_setup_highlight,
             hint=PRICE_CANDLES_HINT),

    PlotSpec("macd", "Commercial Net Positioning MACD", _macd,
             secondary_y=SECONDARY_WITH_PRICE, hint=MACD_HINT),
    # The id stays a literal. "willco" is also a frame column (const.WILLCO_ALIAS),
    # but a plot id is a picker key, not a column name, and the two only happen to
    # spell the same. Swapping in the constant here would read as a claim that a
    # panel is named after the column it draws, which is true of no other spec.
    PlotSpec("willco", "WillCo", _willco, secondary_y=SECONDARY_WITH_PRICE,
             invariant_note="already normalized by OI", hint=WILLCO_HINT),

    PlotSpec("index", "Positioning Index", _index, secondary_y=SECONDARY_WITH_PRICE,
             basis_aware=True, overlay=(const.COMMS_IDX, "Index", [0, 100], False),
             decorate=_setup_highlight, hint=INDEX_HINT),
    PlotSpec("momentum", vc.MOMENTUM_LABEL, _momentum,
             secondary_y=SECONDARY_WITH_PRICE, basis_aware=True,
             overlay=(const.COMM_MOMENTUM, vc.MOMENTUM_LABEL, None, True),
             hint=MOMENTUM_HINT),
    PlotSpec("zscore", "Positioning Z-Score", _zscore,
             secondary_y=SECONDARY_WITH_PRICE, basis_aware=True,
             overlay=(const.COMMS_ZSCORE, "Z-Score", None, True), hint=ZSCORE_HINT),
    PlotSpec("spearman", "Spearman Correlation", _spearman,
             secondary_y=SECONDARY_WITH_PRICE, basis_aware=True,
             overlay=(const.COMMS_SPEARMAN, "Correlation", [-1, 1], True),
             hint=SPEARMAN_HINT),
    # Always contracts, so it sits beside oi_pct as a fixed reference. One axis:
    # neither price nor Open Interest rides behind the bars.
    PlotSpec("net_pos", "Net Positions", _net_pos,
             invariant_note="always in contracts; Net Position % of OI is the share",
             hint=NET_POS_HINT),

    # Five categories rather than three groups; the page supplies them on ctx.category.
    # One axis: unlike net_pos it draws neither Open Interest nor price. Basis-aware
    # like net_pos, and like it cannot overlay: contracts and a fraction share no scale.
    PlotSpec("category_net", "Disaggregated / TFF Net Positions", _category_net,
             basis_aware=True, hint=CATEGORY_NET_HINT),

    # Open Interest on a panel of its own; no other panel carries it on a second
    # axis. Same series on either basis, so the model control does not move it.
    PlotSpec("open_interest", "Open Interest", _open_interest,
             invariant_note="not a positioning metric", hint=OPEN_INTEREST_HINT),

    PlotSpec("oi_pct", "Net Position % of OI", _oi_pct,
             invariant_note="already normalized by OI", hint=OI_PCT_HINT),
    PlotSpec("lrg_sentiment", "Non-Commercial Sentiment", _lrg_sentiment,
             secondary_y=SECONDARY_WITH_PRICE, hint=LRG_SENTIMENT_HINT),

    PlotSpec("max_pain", "Max Pain Options Curve", _max_pain, needs_asset=True,
             invariant_note="not a COT metric", hint=MAX_PAIN_HINT),
    # Secondary axis carries Delta IV rather than price.
    PlotSpec("max_pain_historical", "Price Premium/Discount to Max-Pain Price",
             _max_pain_historical, secondary_y=SECONDARY_ALWAYS, needs_asset=True,
             invariant_note="not a COT metric", hint=MAX_PAIN_HISTORICAL_HINT),
]

REGISTRY = {s.id: s for s in _SPECS}


# --- derived views --------------------------------------------------------------
# The metadata the pages already consume, now computed from one source rather than
# maintained as separate literals that can drift apart.

BASIS_AWARE_PLOTS = {s.id for s in _SPECS if s.basis_aware}

BASIS_OVERLAY_SPEC = {s.id: s.overlay for s in _SPECS if s.overlay is not None}

# Offered but not selected by default. max_pain earned its way back into the
# default stack once its empty state was traced to a reader pinned at the
# pre-move history path (fixed alongside cotmetrics#40) rather than a broken
# producer. The premium/discount history stays opt-in for a different reason:
# the bar series mixes expiries as they roll while the title names only the
# latest one, so a day-over-day move can be a roll artifact rather than
# positioning drift. Since cotmetrics 0.14.0 each snapshot targets the nearest
# open standard monthly, so the roll is monthly rather than several times a
# week, but the stored history before 2026-09-18 is still on the weeklies and
# the series has yet to accumulate a stretch on one expiry. Until it has, it is
# a panel the reader opts into, not one the default stack vouches for.
#
# The z-score is opt-in for a plainer reason: it restates the Positioning Index on a
# different scale, and both stacks are long enough without saying it twice.
# Registry-level so the stack pages cannot disagree about it.
DEFAULT_OFF_PLOTS = frozenset({"max_pain_historical", "zscore"})

BASIS_INVARIANT_NOTE = {s.id: s.invariant_note for s in _SPECS
                        if s.invariant_note is not None}


# --- shared helpers -------------------------------------------------------------

def labels_for(ids, overrides=None):
    """`{id: label}` for a page's picker, in the order given.

    `overrides` lets a page reword a panel whose meaning shifts in its context, e.g.
    Aggregation showing "Net Positions (Sum)" for a frame summed across assets.
    """
    overrides = overrides or {}
    return {i: overrides.get(i, REGISTRY[i].label) for i in ids if i in REGISTRY}


def sanitize_selection(selected, available):
    """Drop ids that no longer exist.

    Plot pickers persist per session, so a saved selection can name a panel that has
    since been retired. Without this the page renders a hole in the grid, or indexes
    a label dict that no longer has the key.
    """
    if not selected:
        return []
    return [p for p in selected if p in available]


def uses_secondary_y(plot_id, show_price=True):
    """Whether this panel needs a secondary axis, given whether price is drawn."""
    spec = REGISTRY.get(plot_id)
    if spec is None:
        return False
    if spec.secondary_y == SECONDARY_ALWAYS:
        return True
    if spec.secondary_y == SECONDARY_WITH_PRICE:
        return bool(show_price)
    return False


def subplot_specs(selected, show_price, num_cols):
    """The `specs` grid make_subplots needs, one cell per selected panel.

    Replaces the `has_secondary` literal list each page kept inline, which had to be
    edited in lockstep with the dispatch chain right below it.
    """
    import math

    rows = math.ceil(len(selected) / num_cols) if selected else 0
    grid = []
    idx = 0
    for _ in range(rows):
        row_specs = []
        for _ in range(num_cols):
            if idx < len(selected):
                row_specs.append(
                    {"secondary_y": uses_secondary_y(selected[idx], show_price)})
                idx += 1
            else:
                row_specs.append(None)  # empty cell in the grid
        grid.append(row_specs)
    return grid


def etf_symbol_for(instrument):
    """The ticker the options curves are actually quoted on, often a proxy ETF.

    Returns None when there is nothing to name, so a caller can leave its title alone.
    """
    symbol = getattr(instrument, "symbol", None)
    if not symbol:
        return None
    from cotmetrics.options_data import ETF_PROXIES
    return ETF_PROXIES.get(symbol, symbol)


def plot_title(plot_id, asset=None, instrument=None, basis_view=None, is_overlay=False,
               label=None):
    """Subplot title for one panel.

    The options curves name the ETF actually quoted, which is often a proxy rather than
    the futures symbol, so the title has to say which one it used. Only panels that
    actually responded to the basis get it in their title: labelling every panel on a
    stacked page would claim the invariant ones changed when they did not.
    """
    spec = REGISTRY.get(plot_id)
    title = label if label is not None else (spec.label if spec else plot_id)

    if spec is not None and spec.needs_asset and instrument is not None:
        etf = etf_symbol_for(instrument)
        if etf:
            if plot_id == "max_pain":
                return f"Options Max Pain ({asset} via {etf})"
            return f"Price Premium/Discount to Max-Pain Price ({asset} via {etf})"
        return title

    if basis_view is not None and spec is not None and spec.basis_aware:
        if is_overlay and spec.overlay is not None:
            return f"{title} (Raw vs % of OI)"
        if is_overlay:
            # Basis-aware but cannot overlay, so it fell back to raw. Say so rather
            # than leaving the one unlabelled panel in a labelled stack.
            return f"{title} ({vc.BASIS_LABELS[const.BASIS_RAW]})"
        return f"{title} ({vc.BASIS_LABELS[basis_view]})"

    return title
