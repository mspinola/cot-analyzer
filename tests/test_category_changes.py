"""The Categories page's change panel: one interval's longs, shorts and spreads.

Store-free, like test_category_traces: these build their own frame.
"""

import numpy as np
import pandas as pd
import pytest
from cotmetrics import categories as cot_categories
from cotmetrics import constants as const

import components.category_changes as cc
import components.category_traces as ct
import viz_config

PALETTE = viz_config.get_palette(sorted(viz_config.get_palette_names())[0])


def _frame(report="disagg", n=30, seed=3):
    """A frame that obeys the report's identity: on either side, every category's
    outright leg plus every reportable spread is open interest."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-05", periods=n, freq="7D")
    df = pd.DataFrame(index=idx)
    df[const.REPORT_DATE_XLS] = idx - pd.Timedelta(days=3)
    specs = cot_categories.categories_for(report)
    longs = pd.Series(0.0, index=idx)
    spreads = pd.Series(0.0, index=idx)
    shorts_left = None
    for spec in specs:
        long_leg = pd.Series(rng.integers(5_000, 90_000, n).astype(float), index=idx)
        df[cot_categories.long_col(spec)] = long_leg
        longs += long_leg
        if spec.spread_col:
            spread = pd.Series(rng.integers(1_000, 30_000, n).astype(float), index=idx)
            df[cot_categories.spread_col(spec)] = spread
            spreads += spread
    df[const.OPEN_INTEREST] = longs + spreads
    # Shorts split the same outright total differently; the last category takes the
    # residual, as the non-reportable leg does in the report.
    shorts_left = longs.copy()
    for spec in specs[:-1]:
        leg = (shorts_left * rng.uniform(0.1, 0.4, n)).round()
        df[cot_categories.short_col(spec)] = leg
        shorts_left -= leg
    df[cot_categories.short_col(specs[-1])] = shorts_left
    for spec in specs:
        df[cot_categories.net_col(spec)] = (
            df[cot_categories.long_col(spec)] - df[cot_categories.short_col(spec)])
    return df, ct.category_series(report, None, PALETTE, frame=df)


def _split(interval):
    total = interval.rows[0]
    assert total.summary and not any(r.summary for r in interval.rows[1:])
    return total, interval.rows[1:]


@pytest.mark.parametrize("report", ["disagg", "tff"])
@pytest.mark.parametrize("weeks", cc.INTERVAL_CHOICES[:3])
def test_each_side_adds_up_to_the_change_in_open_interest(report, weeks):
    """The identity the panel exists to show, on both panels, at every interval."""
    df, series = _frame(report)
    total, cats = _split(cc.interval_changes(df, series, weeks=weeks))

    d_oi = df[const.OPEN_INTEREST].iloc[-1] - df[const.OPEN_INTEREST].iloc[-1 - weeks]
    for side in ("long", "short"):
        assert sum(cc.side_total(r, side) for r in cats) == pytest.approx(d_oi)
        assert cc.side_total(total, side) == pytest.approx(d_oi)
        # The total group is the sum of each leg across the categories.
        assert getattr(total, side) == pytest.approx(sum(getattr(r, side) for r in cats))
    assert total.spread == pytest.approx(sum(r.spread or 0 for r in cats))


def test_a_category_without_a_spreading_leg_has_none_not_zero():
    """Producers and non-reportables: the report prints no spreading for them, which
    is a different fact from their spreading not having changed."""
    df, series = _frame("disagg")
    _, cats = _split(cc.interval_changes(df, series))
    by_label = {r.label: r for r in cats}

    assert by_label["Producer/Merchant"].spread is None
    assert by_label["Non-Reportable"].spread is None
    assert by_label["Managed Money"].spread is not None
    assert [r.label for r in cats] == [s.label for s in series], "one column each"


def test_the_interval_counts_reports_and_names_the_dates_it_covered():
    df, series = _frame()
    dates = cc.report_dates(df)
    interval = cc.interval_changes(df, series, weeks=4)
    assert (interval.start, interval.end) == (dates.iloc[-5], dates.iloc[-1])

    earlier = cc.interval_changes(df, series, weeks=1, end=dates.iloc[10])
    assert (earlier.start, earlier.end) == (dates.iloc[9], dates.iloc[10])
    # A date between two reports is the report before it, not the one after.
    between = dates.iloc[10] + pd.Timedelta(days=2)
    assert cc.interval_changes(df, series, weeks=1, end=between).end == dates.iloc[10]


def test_an_interval_the_frame_cannot_span_is_none_not_a_shorter_one():
    df, series = _frame(n=10)
    assert cc.interval_changes(df, series, weeks=13) is None
    dates = cc.report_dates(df)
    assert cc.interval_changes(df, series, weeks=4, end=dates.iloc[2]) is None
    assert cc.interval_changes(df.iloc[:0], series) is None


def test_net_change_is_longs_added_minus_shorts_added_per_category():
    df, series = _frame("tff")
    interval = cc.interval_changes(df, series, weeks=4)
    nets = {label: value for label, value, _ in cc.net_changes(interval)}

    assert set(nets) == {s.label for s in series}
    for s in series:
        net = df[cot_categories.net_col(s.spec)]
        assert nets[s.label] == pytest.approx(net.iloc[-1] - net.iloc[-5])
    # Every long is someone's short, so the net changes cancel.
    assert sum(nets.values()) == pytest.approx(0)


def test_end_date_options_are_report_dates_newest_first():
    df, _ = _frame()
    options = cc.end_date_options(df, limit=5)
    dates = cc.report_dates(df)
    assert [o["value"] for o in options] == [
        d.strftime("%Y-%m-%d") for d in dates.iloc[::-1].iloc[:5]]


def test_one_group_of_three_bars_per_category_on_one_axis():
    df, series = _frame("disagg")
    interval = cc.interval_changes(df, series)
    fig = cc.build_changes_figure(interval, PALETTE, title="Gold")
    rows = interval.rows
    legs = {t.name: t for t in fig.data}

    assert fig.layout.barmode == "group"
    assert list(legs) == [cc.LONG_NAME, cc.SHORT_NAME, cc.SPREAD_NAME]
    assert {t.yaxis for t in fig.data} <= {None, "y"}, "one row, not two panels"
    assert list(legs[cc.LONG_NAME].y) == [r.long for r in rows]
    assert list(legs[cc.SHORT_NAME].y) == [r.short for r in rows]
    # Each spread figure is drawn once, and not at all where the report prints none.
    assert list(legs[cc.SPREAD_NAME].y) == [r.spread for r in rows]
    assert sum(len(t.y) for t in fig.data if t.name == cc.SPREAD_NAME) == len(rows)


def test_bars_are_coloured_by_leg_and_the_names_by_category():
    df, series = _frame("tff")
    interval = cc.interval_changes(df, series)
    fig = cc.build_changes_figure(interval, PALETTE)
    legs = {t.name: t for t in fig.data}

    # One colour per leg across every group, so long against short reads panel-wide.
    assert legs[cc.LONG_NAME].marker.color == cc.LONG_COLOR
    assert legs[cc.SHORT_NAME].marker.color == cc.SHORT_COLOR
    assert cc.LONG_COLOR != cc.SHORT_COLOR
    assert legs[cc.SPREAD_NAME].marker.pattern.shape == cc.SPREAD_PATTERN
    assert not legs[cc.LONG_NAME].marker.pattern.shape
    # The category's colour moved to its name on the axis.
    ticks = list(fig.layout.xaxis.ticktext)
    assert cc.OPEN_INTEREST_LABEL in ticks[0]
    for s, tick in zip(series, ticks[1:]):
        assert tick.startswith(f'<span style="color:{s.color}">{s.label}<br>')
    assert fig.layout.showlegend is not False


def test_the_axis_holds_every_bar_drawn():
    df, series = _frame("tff")
    interval = cc.interval_changes(df, series, weeks=13)
    fig = cc.build_changes_figure(interval, PALETTE)
    lo, hi = fig.layout.yaxis.range
    values = [v for t in fig.data for v in t.y if v is not None]
    assert lo < min(values + [0]) and hi > max(values + [0])


def test_each_group_carries_its_net_change_under_its_name():
    """In the column it belongs to, not in a line across the top of the panel."""
    df, series = _frame("tff")
    interval = cc.interval_changes(df, series, weeks=4)
    fig = cc.build_changes_figure(interval, PALETTE, title="Gold")
    ticks = list(fig.layout.xaxis.ticktext)

    for row, tick in zip(interval.rows[1:], ticks[1:]):
        assert f"{cc.NET_PREFIX} {cc._signed(row.long - row.short)}" in tick
    # The total group nets to zero by construction, so it says what it totals.
    d_oi = df[const.OPEN_INTEREST].iloc[-1] - df[const.OPEN_INTEREST].iloc[-5]
    assert f"{cc.TOTAL_PREFIX} {cc._signed(d_oi)}" in ticks[0]
    assert cc.NET_PREFIX + " " not in ticks[0]
    assert not [a for a in fig.layout.annotations if a.name == "net_change_readout"]
    assert "Gold" in fig.layout.title.text
    assert f"{interval.end:%Y-%m-%d}" in fig.layout.title.text


def test_a_rise_is_signed_and_a_fall_is_in_parentheses():
    assert cc._signed(3875.0) == "+3,875"
    assert cc._signed(-23830.0) == "(23,830)"
    assert cc._signed(0.0) == "0"
