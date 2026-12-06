"""The N-category panel builders, exercised against a real Plotly figure.

Store-free: these build their own frame and never touch the indexer. The first test
pins that property, because every other test in this file depends on it.
"""

import importlib
import sys

import numpy as np
import pandas as pd
import pytest
from cotmetrics import categories as cot_categories
from cotmetrics import constants as const

import components.category_traces as ct
import components.plot_layout as layout_helpers
import viz_config
import viz_constants as vc

PALETTE = viz_config.get_palette(sorted(viz_config.get_palette_names())[0])
HEADER = " 52"


def test_module_imports_without_the_data_layer():
    """category_traces must not drag in the indexer.

    CI runs against an empty COTDATA_STORE, so a builder module that reaches for the
    store at import would take the whole test file down with it. This is also what
    lets the panels be tested at all: nothing else in this app tests a figure.
    """
    for name in [m for m in sys.modules if m.startswith("cotmetrics.indexer")]:
        del sys.modules[name]
    importlib.reload(ct)
    assert not any(m.startswith("cotmetrics.indexer") for m in sys.modules)


def _frame(report, n=80, seed=3):
    """A category frame shaped like CotIndexer.get_category_data returns."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-05", periods=n, freq="7D")
    df = pd.DataFrame(index=idx)
    df["Open Interest"] = rng.integers(400_000, 600_000, n)
    df["Closing Price"] = rng.uniform(90, 110, n)
    for spec in cot_categories.categories_for(report):
        longs = rng.integers(10_000, 90_000, n)
        shorts = rng.integers(10_000, 90_000, n)
        df[cot_categories.long_col(spec)] = longs
        df[cot_categories.short_col(spec)] = shorts
        df[cot_categories.net_col(spec)] = longs - shorts
        df[cot_categories.pct_oi_col(spec)] = (longs - shorts) / 5_000
        df[cot_categories.index_col(spec, HEADER)] = rng.uniform(0, 100, n)
        df[cot_categories.zscore_col(spec, HEADER)] = rng.normal(0, 1, n)
        df[cot_categories.momentum_col(spec, HEADER)] = rng.normal(0, 10, n)
        if spec.spread_col:
            df[cot_categories.spread_col(spec)] = rng.integers(1_000, 9_000, n)
        if spec.traders_long_col:
            df[cot_categories.traders_long_col(spec)] = rng.integers(5, 90, n)
            df[cot_categories.traders_short_col(spec)] = rng.integers(5, 90, n)
    return df


def _figure(plot_id, show_price=True):
    specs = ct.subplot_specs([plot_id], show_price=show_price, num_cols=1)
    return layout_helpers.get_make_subplots_for_plots(1, 1, [plot_id], specs)


def _named_traces(fig):
    """Real traces only. Legend entries are empty scatters with x=[None]."""
    out = []
    for t in fig.data:
        x = getattr(t, "x", None)
        if x is not None and len(x) and x[0] is not None:
            out.append(t)
    return out


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
@pytest.mark.parametrize("plot_id", list(ct.CATEGORY_SPECS))
def test_every_panel_draws_a_trace_per_category(report, plot_id):
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = ct.build_panel(plot_id, _figure(plot_id), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=False)

    labels = {s.label for s in series}
    drawn = _named_traces(fig)
    assert drawn, plot_id
    # Every drawn series belongs to a selected category or is the price/OI overlay.
    assert {t.name for t in drawn} <= labels | {"Price", "Open Interest"}
    assert labels & {t.name for t in drawn}


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
def test_selecting_fewer_categories_draws_fewer_traces(report):
    df = _frame(report)
    keys = [s.key for s in cot_categories.categories_for(report)]

    def count(selected):
        series = ct.category_series(report, selected, PALETTE, frame=df)
        fig = ct.build_panel("index", _figure("index"), df, series, HEADER, 1, 1,
                             PALETTE, showlegend=False)
        return len([t for t in _named_traces(fig) if t.name != "Price"])

    assert count(None) == len(keys)
    assert count({keys[0]}) == 1


def test_missing_category_columns_are_skipped_not_raised():
    """A frame short a category renders the rest, matching build_category_frame."""
    report = cot_categories.REPORT_TFF
    df = _frame(report)
    dealer = next(s for s in cot_categories.categories_for(report)
                  if s.key == "dealer")
    df = df.drop(columns=[c for c in df.columns if c.startswith(dealer.prefix)])

    series = ct.category_series(report, None, PALETTE, frame=df)
    assert "dealer" not in {s.key for s in series}

    fig = ct.build_panel("net_pos", _figure("net_pos"), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=False)
    assert "Dealer/Intermediary" not in {t.name for t in _named_traces(fig)}


def test_spreading_panel_omits_the_spreadless_categories():
    report = cot_categories.REPORT_DISAGG
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = ct.build_panel("spread", _figure("spread"), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=False)

    names = {t.name for t in _named_traces(fig)} - {"Price"}
    assert names == {"Swap Dealers", "Managed Money", "Other Reportable"}


def test_gross_long_short_puts_shorts_below_the_axis():
    report = cot_categories.REPORT_DISAGG
    df = _frame(report)
    mm = next(s for s in cot_categories.categories_for(report)
              if s.key == "managed_money")
    series = ct.category_series(report, {"managed_money"}, PALETTE, frame=df)
    fig = ct.build_panel("long_short", _figure("long_short"), df, series, HEADER,
                         1, 1, PALETTE, showlegend=False)

    values = [np.asarray(t.y, dtype=float) for t in _named_traces(fig)
              if t.name == mm.label]
    assert any((v > 0).all() for v in values)
    assert any((v < 0).all() for v in values)


def test_net_pos_keeps_its_secondary_axis_without_price():
    """Net Positions puts Open Interest on the secondary axis, not price.

    So its cell needs that axis whether or not the price overlay is on. A boolean
    "needs secondary if show_price" would silently drop the OI series.
    """
    assert ct.uses_secondary_y("net_pos", show_price=False)
    assert not ct.uses_secondary_y("index", show_price=False)
    assert ct.uses_secondary_y("index", show_price=True)
    assert not ct.uses_secondary_y("traders", show_price=True)


def test_subplot_specs_grid_shape_matches_the_selection():
    grid = ct.subplot_specs(["net_pos", "index", "traders"], True, 2)
    assert len(grid) == 2 and all(len(r) == 2 for r in grid)
    assert grid[0][0]["secondary_y"] is True     # net_pos
    assert grid[1][0]["secondary_y"] is False    # traders
    assert grid[1][1]["secondary_y"] is False    # empty cell


def _yrange(fig, secondary=False):
    return (fig.layout.yaxis2 if secondary else fig.layout.yaxis).range


@pytest.mark.parametrize("plot_id", ["spread", "traders", "net_pos", "pct_oi",
                                     "zscore", "momentum", "long_short"])
def test_panels_fit_the_visible_window_not_all_history(plot_id):
    """The axis must fit what the chart opens on, not every point in the trace.

    Plotly autoranges y over the whole trace while get_update_xaxes_for_plots opens
    the chart on the last visible_weeks() only. Measured over the real 42-market
    universe, that left the worst spreading panel using 7% of its axis. The clientside
    autoscale only fires on a pan or zoom, so the first render, which is the view most
    people never touch, was the one that looked wrong.
    """
    report = cot_categories.REPORT_DISAGG
    df = _frame(report, n=400, seed=11)
    # A historical spike far outside the visible window: the axis must ignore it.
    spike = df.columns[df.columns.str.contains("Net Pos|Long|Short|Spread|Traders|Idx|Zscore|Move")]
    df.loc[df.index[:50], spike] = df[spike].abs().max().max() * 50

    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = ct.build_panel(plot_id, _figure(plot_id), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=False)

    rng = _yrange(fig)
    assert rng is not None, f"{plot_id} left the axis autoranged"

    window = df.iloc[-ct.visible_weeks():]
    drawn = [np.asarray(t.y, dtype=float) for t in _named_traces(fig)
             if t.name not in ("Price", "Open Interest")]
    vis_lo = min(v[-len(window):].min() for v in drawn)
    vis_hi = max(v[-len(window):].max() for v in drawn)

    assert rng[0] <= vis_lo and rng[1] >= vis_hi, (
        f"{plot_id} clips visible data: range {rng} vs data [{vis_lo}, {vis_hi}]")
    span = rng[1] - rng[0]
    assert (vis_hi - vis_lo) / span >= 0.5, (
        f"{plot_id} visible data uses only {(vis_hi - vis_lo) / span:.0%} of its axis")


def test_zero_stays_in_range_only_where_a_zero_line_is_drawn():
    """Anchoring a trader-count axis at zero is what wasted its height.

    Counts and spreading never approach zero, so their axes should not reach for it.
    Net positions and gross long/short draw a zero line, so theirs must.
    """
    report = cot_categories.REPORT_DISAGG
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)

    def rng(pid):
        return _yrange(ct.build_panel(pid, _figure(pid), df, series, HEADER, 1, 1,
                                      PALETTE, showlegend=False))

    # Counts and contract totals cannot be negative, so padding must not invent
    # negative space. Whether the axis is tight enough is pinned by
    # test_panels_fit_the_visible_window_not_all_history, which measures utilisation.
    for pid in ("traders", "spread"):
        lo, _ = rng(pid)
        assert lo >= 0, f"{pid} axis goes negative ({lo}) for a non-negative quantity"

    for pid in ("net_pos", "long_short"):
        lo, hi = rng(pid)
        assert lo <= 0 <= hi, f"{pid} draws a zero line but zero is off-axis"


def test_index_panel_keeps_its_fixed_scale():
    """The 0-100 index is a bounded scale, so it must not be refitted to the data."""
    report = cot_categories.REPORT_TFF
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = ct.build_panel("index", _figure("index"), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=False)
    assert tuple(_yrange(fig)) == (0, 100)


def _facet(df, series, plots, show_price=True):
    rows, cols = ct.facet_shape(plots, series, show_price)
    fig = layout_helpers.get_make_subplots_for_facets(
        rows, cols, ct.facet_titles(plots, series, show_price),
        ct.facet_specs(plots, series, show_price))
    return ct.build_facet_figure(fig, df, series, plots, HEADER, PALETTE,
                                 show_price=show_price), rows, cols


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
def test_facet_gives_each_category_its_own_row(report):
    """Small multiples: a row per category, a column per panel, plus context rows.

    This is the answer to five series crossing on one axis, and the reason it works is
    that each row carries one series, so nothing occludes anything.
    """
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    plots = ["net_pos", "index"]
    fig, rows, cols = _facet(df, series, plots)

    # 5 categories + a price row + an open-interest row (net_pos is selected).
    assert rows == len(series) + 2
    assert cols == len(plots)

    per_cell = {}
    for t in fig.data:
        per_cell.setdefault(t.yaxis, []).append(t)
    assert all(len(v) == 1 for v in per_cell.values()), \
        "a faceted cell must hold exactly one series"


def test_facet_shares_one_y_scale_per_panel():
    """Rows must be comparable, so a panel's scale spans every category.

    Per-row autoscaling would make equal-looking wiggles mean different magnitudes,
    which is a lie by omission in a small-multiples grid.
    """
    report = cot_categories.REPORT_DISAGG
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig, rows, _ = _facet(df, series, ["net_pos"], show_price=False)

    ranges = {tuple(fig.layout[k].range) for k in fig.layout
              if k.startswith("yaxis") and fig.layout[k].range}
    # The category rows share one range; the open-interest row has its own.
    assert len(ranges) == 2, ranges


def test_facet_context_rows_replace_the_second_y_axis():
    """Price and open interest get their own rows rather than a second scale.

    Two scales on one plot align arbitrarily and imply a correlation the data does not
    contain, which is why the overlay's secondary axis does not survive faceting.
    """
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)

    fig, _, _ = _facet(df, series, ["net_pos"])
    names = {t.name for t in fig.data}
    assert {"Price", "Open Interest"} <= names
    assert not any(getattr(t, "yaxis", "y").endswith("2") and t.name == "Price"
                   for t in fig.data)

    # Open interest is a Net Positions companion, so it appears only alongside it.
    fig2, _, _ = _facet(df, series, ["index"])
    assert "Open Interest" not in {t.name for t in fig2.data}


def test_momentum_is_diverging_columns_when_faceted():
    """A signed change reads as a column on a baseline, not as a line.

    Colour encodes polarity here, so it comes from the validated diverging pair rather
    than from the category palette, which would say "this bar is Managed Money" when it
    means "this went down".
    """
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    fig, _, _ = _facet(df, series, ["momentum"], show_price=False)

    bars = [t for t in fig.data if t.type == "bar"]
    assert len(bars) == len(series)

    used = set()
    for t in bars:
        used.update(t.marker.color)
    assert used <= {vc.CATEGORY_DIVERGING_UP, vc.CATEGORY_DIVERGING_DOWN}
    assert vc.CATEGORY_DIVERGING_UP in used and vc.CATEGORY_DIVERGING_DOWN in used

    # Overlay keeps lines: five bar series on one axis would occlude each other.
    overlay = ct.build_panel("momentum", _figure("momentum"), df, series, HEADER,
                             1, 1, PALETTE, showlegend=False)
    assert not any(t.type == "bar" for t in overlay.data)


def test_momentum_columns_sit_on_a_zero_baseline():
    df = _frame(cot_categories.REPORT_TFF)
    series = ct.category_series(cot_categories.REPORT_TFF, None, PALETTE, frame=df)
    fig, _, _ = _facet(df, series, ["momentum"], show_price=False)
    lo, hi = fig.layout.yaxis.range
    assert lo <= 0 <= hi


def test_sanitize_selection_drops_unknown_ids():
    assert ct.sanitize_selection(["index", "no_such_plot"]) == ["index"]
    assert ct.sanitize_selection([]) == list(ct.DEFAULT_PLOTS)
    assert ct.sanitize_selection(None) == list(ct.DEFAULT_PLOTS)


def test_labels_for_covers_every_spec():
    assert set(ct.labels_for()) == set(ct.CATEGORY_SPECS)
    assert all(isinstance(v, str) and v for v in ct.labels_for().values())


def _by_name(fig, name):
    return [t for t in fig.data if t.name == name]


def test_price_overlay_starts_switched_off():
    """The green price line is opt-in where it rides a second axis.

    Both halves matter and they are different traces: the drawn overlay, and the
    empty scatter that puts Price in the legend. Plotly toggles a whole legendgroup
    from its entry, so an entry that disagreed with the traces it controls would
    render ungreyed over a panel drawing nothing, and the reader's first click would
    hide what was already hidden.
    """
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    fig = ct.build_panel("index", _figure("index"), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=True)

    price = _by_name(fig, "Price")
    assert price, "the overlay view still draws a price trace"
    assert all(t.visible == "legendonly" for t in price)

    # Every category series is unaffected: only price is opt-in.
    assert all(t.visible in (True, None)
               for t in _named_traces(fig) if t.name != "Price")


def test_faceted_price_row_is_not_an_overlay_and_still_draws():
    """Price as its own row keeps drawing.

    The rule is about a second scale on someone else's panel, not about price. A
    facet row has its own axis, and there is no legend in this view at all, so
    hiding it would remove the row with no way to ask for it back.
    """
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    fig, _, _ = _facet(df, series, ["index"])

    price = _by_name(fig, "Price")
    assert price
    assert all(t.visible in (True, None) for t in price)


def test_a_stack_led_by_net_positions_still_offers_price_in_the_legend():
    """The legend-owning panel need not be the one drawing price.

    Net Positions gives its second axis to open interest, so it advertises no Price
    entry; the panels after it still draw price overlays. With the overlay off by
    default, an entry-less figure would strand them: hidden, with nothing to click.
    """
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    plots = ["net_pos", "index"]

    specs = ct.subplot_specs(plots, show_price=True, num_cols=1)
    fig = layout_helpers.get_make_subplots_for_plots(2, 1, plots, specs)
    for i, plot_id in enumerate(plots):
        fig = ct.build_panel(plot_id, fig, df, series, HEADER, i + 1, 1, PALETTE,
                             show_price=True, showlegend=(i == 0))

    def entries():
        return [t for t in fig.data
                if t.name == "Price" and t.x is not None and len(t.x)
                and t.x[0] is None]

    assert not entries(), "the precondition this guards: no entry from panel one"
    fig = ct.ensure_price_legend_entry(fig, PALETTE)
    added = entries()
    assert len(added) == 1
    assert added[0].visible == "legendonly"
    assert added[0].legendgroup == "price"


def test_the_price_entry_is_not_duplicated_when_one_already_exists():
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    fig = ct.build_panel("index", _figure("index"), df, series, HEADER, 1, 1,
                         PALETTE, showlegend=True)

    before = len([t for t in fig.data if t.name == "Price"])
    ct.ensure_price_legend_entry(fig, PALETTE)
    assert len([t for t in fig.data if t.name == "Price"]) == before


def test_no_price_entry_is_invented_when_nothing_drew_one():
    """A stack of Net Positions alone draws no price at all, so an entry would
    control nothing."""
    df = _frame(cot_categories.REPORT_DISAGG)
    series = ct.category_series(cot_categories.REPORT_DISAGG, None, PALETTE, frame=df)
    fig = ct.build_panel("net_pos", _figure("net_pos"), df, series, HEADER, 1, 1,
                         PALETTE, show_price=True, showlegend=True)

    ct.ensure_price_legend_entry(fig, PALETTE)
    assert not [t for t in fig.data if t.name == "Price"]


# --- the banded fill under the net lines -------------------------------------------

def _bands(values, n=None):
    values = np.asarray(values, dtype=float)
    idx = pd.date_range("2024-01-02", periods=len(values), freq="7D")
    return ct.net_bands(idx, values)


def test_net_bands_stack_outward_from_zero_on_each_side():
    """Zero to the inner line is the inner category's; from there out is the outer's."""
    x, lower, upper = _bands([[10, 30, -5, -20]])
    assert len(x) == 1
    # long side: 10 owns [0, 10], 30 owns [10, 30]; the shorts have nothing there
    assert lower[0, :, 0].tolist() == [0, 10, 0, 0]
    assert upper[0, :, 0].tolist() == [10, 30, 0, 0]
    # short side mirrors it
    assert lower[0, :, 1].tolist() == [0, 0, 0, -5]
    assert upper[0, :, 1].tolist() == [0, 0, -5, -20]


def test_net_bands_tile_each_side_without_overlap_or_gap():
    """Every patch has exactly one owner: the bands on a side sum to the outermost line."""
    rng = np.random.default_rng(7)
    values = rng.normal(0, 20_000, (60, 5)).cumsum(axis=0)
    x, lower, upper = _bands(values)
    thickness = np.abs(upper - lower)
    assert np.allclose(thickness[:, :, 0].sum(axis=1), np.abs(upper[:, :, 0]).max(axis=1))
    assert np.allclose(thickness[:, :, 1].sum(axis=1), np.abs(upper[:, :, 1]).max(axis=1))


def test_net_bands_add_a_point_where_two_lines_cross_between_reports():
    """Without the crossing point the band changes owner mid-week and leaves a wedge."""
    x, lower, upper = _bands([[10, 20], [20, 10]])
    assert len(x) == 4, "two reports, plus the crossing between them from each side"
    assert x[1] == x[2] == x[0] + (x[3] - x[0]) / 2
    # Both lines are at 15 there. Up to the crossing the first line is the inner one
    # and owns [0, 15]; from it on the second line does. The other band is empty.
    assert (lower[1, :, 0].tolist(), upper[1, :, 0].tolist()) == ([0, 15], [15, 15])
    assert (lower[2, :, 0].tolist(), upper[2, :, 0].tolist()) == ([15, 0], [15, 15])


def _assert_tiles(x, lower, upper, values, index):
    """Between every pair of consecutive points, each side is tiled exactly once.

    Checked at the MIDDLE of each drawn segment, not at the points: Plotly draws
    straight edges between them, and a band can be right at both ends of a segment
    and wrong all the way along it.
    """
    t = pd.DatetimeIndex(index).as_unit("ns").asi8.astype(float)
    xt = pd.DatetimeIndex(x).as_unit("ns").asi8.astype(float)
    v = np.nan_to_num(np.asarray(values, dtype=float))
    for p in range(len(xt) - 1):
        if xt[p] == xt[p + 1]:
            continue        # the two sides of one crossing: a vertical step, no area
        mid = (xt[p] + xt[p + 1]) / 2
        truth = np.array([np.interp(mid, t, v[:, i]) for i in range(v.shape[1])])
        lo, up = (lower[p] + lower[p + 1]) / 2, (upper[p] + upper[p + 1]) / 2
        for side, sign in enumerate((1.0, -1.0)):
            on = np.clip(truth * sign, 0, None)
            # each category's band ends on its own line
            assert np.allclose(up[:, side] * sign, on), (p, side)
            # and starts where the next one in ends: sorted, they stack with no gap
            # and no overlap, from zero out to the outermost line
            spans = sorted((lo[i, side] * sign, up[i, side] * sign)
                           for i in range(len(on)) if on[i] > 0)
            edge = 0.0
            for start, stop in spans:
                assert np.isclose(start, edge), (p, side, spans)
                edge = stop


def test_net_bands_tile_between_the_points_through_a_run_of_crossings():
    """Two lines trading places week after week, the case that left dark notches."""
    values = [[30, 20, -50], [20, 30, -50], [35, 25, -60], [25, 35, -60], [40, 10, -50]]
    idx = pd.date_range("2024-01-02", periods=len(values), freq="7D")
    x, lower, upper = ct.net_bands(idx, np.asarray(values, dtype=float))
    _assert_tiles(x, lower, upper, values, idx)
    # four crossings, each emitted from both sides
    assert len(x) == len(values) + 2 * 4


def test_net_bands_tile_between_the_points_on_random_walks():
    rng = np.random.default_rng(11)
    values = rng.normal(0, 20_000, (80, 5)).cumsum(axis=0)
    idx = pd.date_range("2024-01-02", periods=len(values), freq="7D")
    x, lower, upper = ct.net_bands(idx, values)
    _assert_tiles(x, lower, upper, values, idx)
    assert (np.diff(pd.DatetimeIndex(x).asi8) >= 0).all(), "x never runs backwards"


def test_net_bands_add_a_point_where_a_line_crosses_zero():
    x, lower, upper = _bands([[10], [-30]])
    assert len(x) == 3
    assert x[1] == x[0] + (x[2] - x[0]) / 4          # a quarter of the way to -30
    assert upper[1, 0].tolist() == [0, 0]
    assert upper[0, 0].tolist() == [10, 0] and upper[2, 0].tolist() == [0, -30]


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_net_bands_keep_their_dates_whatever_unit_the_index_carries(unit):
    """The store's index is not nanosecond; the bands once landed in January 1970."""
    idx = pd.date_range("2024-01-02", periods=2, freq="7D").as_unit(unit)
    x, _, _ = ct.net_bands(idx, np.array([[10.0, 20.0], [20.0, 10.0]]))
    assert x[0] == idx[0] and x[-1] == idx[-1]
    assert x[1] == x[2] == pd.Timestamp("2024-01-05 12:00")


def test_net_bands_read_a_missing_value_as_flat():
    _, lower, upper = _bands([[np.nan, 5]])
    assert upper[0, :, 0].tolist() == [0, 5] and lower[0, :, 0].tolist() == [0, 0]


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
@pytest.mark.parametrize("plot_id", ["net_pos", "pct_oi"])
def test_net_panels_carry_bands_under_the_lines_in_overlay(report, plot_id):
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = _figure(plot_id)
    ct.build_panel(plot_id, fig, df, series, HEADER, 1, 1, PALETTE)

    fills = [t for t in fig.data if t.fill == "tonexty"]
    assert fills, "the net panels shade the space between the lines"
    assert all(t.hoverinfo == "skip" and t.showlegend is False for t in fills)
    # a fill pairs with the invisible lower edge drawn immediately before it
    for i, t in enumerate(fig.data):
        if t.fill == "tonexty":
            assert fig.data[i - 1].fill is None and fig.data[i - 1].line.width == 0
    # under the lines: every band comes before the first real category line
    first_line = next(i for i, t in enumerate(fig.data)
                      if t.line.width != 0 and t.name in {s.label for s in series})
    assert max(i for i, t in enumerate(fig.data) if t.fill == "tonexty") < first_line
    # WebGL traces paint beneath every SVG one, so fills and the lines over them are all SVG
    assert all(t.type == "scatter" for t in fig.data[:first_line + len(series)])
    # each fill is its own category's colour, and toggles with that category's legend entry
    by_label = {s.label: s for s in series}
    for t in fills:
        assert t.fillcolor == ct.hex_to_rgba(by_label[t.name].color, vc.CATEGORY_BAND_ALPHA)
        assert t.legendgroup == t.name.lower()


def test_other_panels_carry_no_fill():
    report = cot_categories.REPORT_TFF
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    for layout_facet in (False, True):
        fig = _figure("index")
        ct.build_panel("index", fig, df, series[:1] if layout_facet else series,
                       HEADER, 1, 1, PALETTE, facet=layout_facet)
        assert not [t for t in fig.data if t.fill]


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
def test_faceted_net_rows_shade_their_one_line_to_zero(report):
    """Small multiples: no bands (one category per row), the line itself fills to zero."""
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig, _, _ = _facet(df, series, ["net_pos", "pct_oi", "index"], show_price=False)

    by_label = {s.label: s for s in series}
    filled = [t for t in fig.data if t.fill]
    assert not [t for t in fig.data if t.fill == "tonexty"]
    # every category row of the two net columns, and nothing in the index column
    assert len(filled) == 2 * len(series)
    for t in filled:
        assert t.fill == "tozeroy" and t.type == "scatter"
        assert t.fillcolor == ct.hex_to_rgba(by_label[t.name].color, vc.CATEGORY_BAND_ALPHA)
        assert t.line.width != 0, "the fill rides on the visible line, not a second trace"


@pytest.mark.parametrize("report", list(cot_categories.REPORT_CHOICES))
@pytest.mark.parametrize("plot_id", ["net_pos", "pct_oi"])
def test_net_panels_shade_only_the_banded_categories(report, plot_id):
    """Five bands read as a stacked chart of blended colours; each report shades fewer."""
    df = _frame(report)
    series = ct.category_series(report, None, PALETTE, frame=df)
    fig = _figure(plot_id)
    ct.build_panel(plot_id, fig, df, series, HEADER, 1, 1, PALETTE)

    shaded = {t.name for t in fig.data if t.fill == "tonexty"}
    assert shaded == {s.label for s in series if s.band}
    assert shaded < {s.label for s in series}
    # the unshaded categories are still drawn as lines
    lines = {t.name for t in fig.data if not t.fill and t.line.width != 0}
    assert {s.label for s in series} <= lines


def _spread_frame(report="tff", n=8):
    idx = pd.date_range("2024-01-02", periods=n, freq="7D")
    df = pd.DataFrame({const.OPEN_INTEREST: np.full(n, 100_000.0)}, index=idx)
    specs = cot_categories.categories_for(report)
    for spec in specs:
        df[cot_categories.net_col(spec)] = 0.0
    for i, spec in enumerate(s for s in specs if s.spread_col):
        df[cot_categories.spread_col(spec)] = 1_000.0 * (i + 1)
    return df, ct.category_series(report, None, PALETTE, frame=df)


@pytest.mark.parametrize("report", ["tff", "disagg"])
def test_open_interest_less_spread_takes_out_every_categorys_spread(report):
    """Each category's spread sits on both sides of the book once, as open interest
    counts it, so the outright total is open interest minus their sum."""
    df, series = _spread_frame(report)
    spread = sum(df[cot_categories.spread_col(s.spec)] for s in series
                 if cot_categories.spread_col(s.spec) in df.columns)
    assert (spread > 0).all(), "the precondition this guards"

    out = ct.open_interest_less_spread(df, series)
    assert (out == df[const.OPEN_INTEREST] - spread).all()


def test_open_interest_less_spread_reads_a_missing_week_as_no_spread():
    df, series = _spread_frame()
    first = next(cot_categories.spread_col(s.spec) for s in series
                 if cot_categories.spread_col(s.spec) in df.columns)
    full = ct.open_interest_less_spread(df, series).iloc[0]
    df.loc[df.index[0], first] = np.nan

    out = ct.open_interest_less_spread(df, series)
    assert out.notna().all()
    assert out.iloc[0] == full + 1_000.0


def test_open_interest_less_spread_is_none_without_any_spread_column():
    """Nothing to take out is not the same as a spread of zero: the caller draws the
    total alone instead of a second copy of it."""
    df, series = _spread_frame()
    bare = df[[c for c in df.columns if not c.endswith(" Spread")]]
    assert ct.open_interest_less_spread(bare, series) is None


def _guide_frame(report, n=160):
    """A category frame as cotmetrics builds it, long enough to be profiled."""
    rng = np.random.default_rng(11)
    idx = pd.date_range("2020-01-07", periods=n, freq="7D")
    df = pd.DataFrame({const.OPEN_INTEREST: np.full(n, 200_000.0)}, index=idx)
    df[const.REPORT_DATE_XLS] = idx
    for i, spec in enumerate(cot_categories.categories_for(report)):
        net = rng.normal(0, 4_000, n).cumsum() + (i - 2) * 30_000
        df[cot_categories.net_col(spec)] = net
        df[cot_categories.pct_oi_col(spec)] = (net / 200_000 * 100).round(2)
    return df, ct.category_series(report, None, PALETTE, frame=df)


@pytest.mark.parametrize("report", ["tff", "disagg"])
def test_every_category_has_a_definition(report):
    keys = {s.key for s in cot_categories.categories_for(report)}
    assert set(ct.CATEGORY_NOTES[report]) == keys
    assert all(ct.CATEGORY_NOTES[report].values())


def test_the_two_reports_other_reportable_are_defined_apart():
    """Same key, same label, different traders: the notes must not be shared."""
    assert (ct.CATEGORY_NOTES["tff"]["other_reportable"]
            != ct.CATEGORY_NOTES["disagg"]["other_reportable"])


@pytest.mark.parametrize("report", ["tff", "disagg"])
def test_report_of_reads_the_report_off_the_series(report):
    _, series = _guide_frame(report)
    assert ct.report_of(series) == report
    # Even from the two categories whose keys both reports use.
    shared = [s for s in series if s.spec.key in ("other_reportable", "nonreportable")]
    assert len(shared) == 2 and ct.report_of(shared) == report
    assert ct.report_of([]) is None


@pytest.mark.parametrize("report", ["tff", "disagg"])
def test_the_guide_gives_each_category_its_definition_and_this_markets_record(report):
    df, series = _guide_frame(report)
    guide = ct.category_guide(df, series)
    profile = cot_categories.category_profile(df, report)

    for s in series:
        # Named in the colour of its line, then defined.
        assert (f'<b><span style="color:{s.color}">{s.label}</span></b>: '
                f"{ct.CATEGORY_NOTES[report][s.spec.key]}") in guide
        p = profile["categories"][s.spec.key]
        assert (f"{ct.GUIDE_BULLET}Net long {p['long_share']:.0%} of weeks"
                in guide)
    # Three bullets of this market's record under every definition.
    assert guide.count(ct.GUIDE_BULLET) == 3 * len(series)
    entries = guide.split("<br>")
    for s in series:
        at = next(i for i, line in enumerate(entries) if f">{s.label}</span>" in line)
        record = [line for line in entries[at + 1:at + 6]
                  if line.startswith(ct.GUIDE_BULLET)]
        assert len(record) == 3
    assert f"{profile['weeks']:,} reports since" in guide
    assert "trade against each other most" in guide
    assert "\n" not in guide, "Plotly hover text ignores newlines; lines are <br>"


def test_the_guide_falls_back_to_definitions_on_a_short_history():
    df, series = _guide_frame("tff", n=40)
    guide = ct.category_guide(df, series)

    assert ct.GUIDE_BULLET not in guide and "reports since" not in guide
    assert all(s.label in guide for s in series)


def test_the_readout_carries_the_guide_as_its_hover():
    from plotly.subplots import make_subplots

    df, series = _guide_frame("tff")
    fig = make_subplots(rows=1, cols=1, specs=[[{"secondary_y": True}]])
    fig = ct.add_latest_net_readout(fig, df, series, 1, 1)
    readout = next(a for a in fig.layout.annotations
                   if a.name == "category_net_latest_readout")

    assert readout.hovertext == ct.category_guide(df, series)
    assert readout.captureevents
