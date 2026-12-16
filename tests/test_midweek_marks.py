"""The mid-week marks on Net Positions: ticks on the weekly bars, open bars for a week
still waiting on its weekly report.

What these pin is that the weekly panel is untouched by them (same bars, same band,
same first readout line), that a mark sits on the bar it belongs to, and the two
ways a Monday snapshot can lack a bar.

Store-free, like test_net_range_band: the frames are built here.
"""

import cotmetrics.cadence as cadence
import cotmetrics.constants as const
import numpy as np
import pandas as pd
from plotly.subplots import make_subplots

import components.plot_registry as registry
import components.plot_traces as pt
import viz_config
from components import controls
from components.plot_layout import BAR_GAP

PALETTE = viz_config.get_palette(sorted(viz_config.get_palette_names())[0])
COLS = (const.COMM_NET, const.LARGE_NET, const.SMALL_NET)
DAY = pd.Timedelta(days=1)


def _weekly(n=60, seed=3):
    """Tuesdays to 2026-12-08, then three Wednesdays: the frame after the cutover."""
    rng = np.random.default_rng(seed)
    idx = list(pd.date_range(end="2026-12-08", periods=n - 3, freq="7D"))
    idx += [pd.Timestamp(d) for d in ("2026-12-16", "2026-12-23", "2026-12-30")]
    df = pd.DataFrame(index=pd.DatetimeIndex(idx))
    for col in COLS:
        df[col] = rng.uniform(-50_000, 50_000, n).round()
    return df


def _midweek(dates, seed=5):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(index=pd.DatetimeIndex(dates, name=const.DATE))
    for col in COLS:
        frame[col] = rng.uniform(-50_000, 50_000, len(frame)).round()
    return frame


PAIRED = ["2026-12-14", "2026-12-21", "2026-12-28"]
PENDING = "2027-01-04"


def _figure():
    return make_subplots(rows=1, cols=1, specs=[[{"secondary_y": True}]])


def _net_pos(df, midweek=None, **kw):
    return pt.get_net_pos_plot(_figure(), df, *COLS, 1, 1, PALETTE, midweek=midweek, **kw)


def _bars(fig):
    return [t for t in fig.data if t.type == "bar"]


def _marks(fig, pending=False):
    return [t for t in fig.data if pt.MIDWEEK_NAME_SUFFIX in (t.name or "")
            and ("(pending)" in t.name) == pending]


def _readout(fig):
    return next(a.text for a in fig.layout.annotations if a.name == "net_latest_readout")


def _segments(trace):
    """A None-separated line trace as a list of (xs, ys) runs."""
    runs, xs, ys = [], [], []
    for x, y in zip(trace.x, trace.y):
        if x is None:
            runs.append((xs, ys))
            xs, ys = [], []
        else:
            xs.append(pd.Timestamp(x))
            ys.append(y)
    return runs


def test_no_midweek_draws_the_panel_exactly_as_before():
    df = _weekly()
    plain = _net_pos(df, range_weeks=26)
    for empty in (None, _midweek([])):
        fig = _net_pos(df, midweek=empty, range_weeks=26)
        assert fig.to_json() == plain.to_json()


def test_the_weekly_bars_band_and_first_readout_line_do_not_move():
    df = _weekly()
    plain = _net_pos(df, range_weeks=26)
    fig = _net_pos(df, midweek=_midweek(PAIRED + [PENDING]), range_weeks=26)
    for before, after in zip(_bars(plain), _bars(fig)):
        assert list(after.x) == list(before.x)
        assert list(after.y) == list(before.y)
    band = [t for t in fig.data if "range" in (t.name or "")]
    plain_band = [t for t in plain.data if "range" in (t.name or "")]
    assert len(band) == len(plain_band) == 2
    for after, before in zip(band, plain_band):
        np.testing.assert_array_equal(after.y, before.y)      # NaN-aware
    assert _readout(fig).split("<br>")[0] == _readout(plain)


def test_bar_slots_is_plotlys_grouped_bar_arithmetic():
    """Three bars share the smallest date gap less the bar gap; the middle bar is
    centred on its date."""
    width, centres = pt.bar_slots(pd.date_range("2026-01-06", periods=10, freq="7D"))
    assert width == pd.Timedelta(days=7) * (1 - BAR_GAP) / 3
    assert centres == [-width, pd.Timedelta(0), width]
    # A six-day gap (a holiday report dated Monday) narrows every slot, as it does
    # in Plotly, which sizes all bars from the smallest gap.
    holiday = pd.DatetimeIndex(["2018-12-18", "2018-12-24", "2019-01-01"])
    assert pt.bar_slots(holiday)[0] == pd.Timedelta(days=6) * (1 - BAR_GAP) / 3
    # One row has no gap to measure; a week is the answer that changes nothing.
    assert pt.bar_slots(pd.DatetimeIndex(["2026-12-16"]))[0] == (
        pd.Timedelta(days=7) * (1 - BAR_GAP) / 3)


def test_the_bars_are_pinned_to_the_slots_the_marks_use():
    df = _weekly()
    fig = _net_pos(df, midweek=_midweek(PAIRED))
    width, centres = pt.bar_slots(df.index)
    ms = pd.Timedelta(milliseconds=1)
    for bar, centre in zip(_bars(fig), centres):
        assert bar.width == width / ms
        assert bar.offset == (centre - width / 2) / ms
    # Without marks nothing is pinned: Plotly lays the bars out itself, as before.
    assert all(b.width is None and b.offset is None for b in _bars(_net_pos(df)))


def test_each_tick_spans_its_own_groups_bar_in_the_snapshots_week():
    df = _weekly()
    mid = _midweek(PAIRED)
    fig = _net_pos(df, midweek=mid)
    width, centres = pt.bar_slots(df.index)
    ticks = _marks(fig)
    assert len(ticks) == 3
    for slot, (tick, col) in enumerate(zip(ticks, COLS)):
        runs = _segments(tick)
        assert len(runs) == len(PAIRED)
        for snap, (xs, ys) in zip(PAIRED, runs):
            week = pd.Timestamp(snap) + 2 * DAY          # the Wednesday bar
            centre = week + centres[slot]
            assert xs == [centre - width / 2, centre + width / 2]
            assert ys == [mid.at[snap, col]] * 2
        assert tick.line.color == pt.MIDWEEK_INK


def test_marks_join_their_groups_legendgroup():
    """Hiding a group from the legend must hide its marks with its bars."""
    fig = _net_pos(_weekly(), midweek=_midweek(PAIRED + [PENDING]))
    groups = [b.legendgroup for b in _bars(fig)]
    assert [t.legendgroup for t in _marks(fig)] == groups
    assert [t.legendgroup for t in _marks(fig, pending=True)] == groups
    assert not any(t.showlegend for t in _marks(fig) + _marks(fig, pending=True))


def test_a_snapshot_newer_than_the_last_bar_is_an_open_bar_in_the_coming_slot():
    df = _weekly()
    mid = _midweek(PAIRED + [PENDING])
    fig = _net_pos(df, midweek=mid)
    width, centres = pt.bar_slots(df.index)
    for slot, (trace, col) in enumerate(zip(_marks(fig, pending=True), COLS)):
        (xs, ys), = _segments(trace)
        centre = pd.Timestamp(PENDING) + 2 * DAY + centres[slot]
        left, right = centre - width / 2, centre + width / 2
        assert xs == [left, left, right, right]
        assert ys == [0, mid.at[PENDING, col], mid.at[PENDING, col], 0]
        assert trace.line.color == PALETTE[slot]
    # ... and it is dated on a second readout line, under the weekly one.
    second = _readout(fig).split("<br>")[1]
    assert "Mon Jan 4" in second
    assert pt.format_net(mid.at[PENDING, const.COMM_NET]) in second


def test_no_second_readout_line_once_the_weekly_report_is_out():
    fig = _net_pos(_weekly(), midweek=_midweek(PAIRED))
    assert "<br>" not in _readout(fig)
    assert not _marks(fig, pending=True)


def test_a_holiday_week_with_no_weekly_report_is_an_open_bar_not_a_tick():
    """Christmas week 2026 has a Wednesday release (Monday's positions) and no
    Friday one. Its snapshot must not be drawn on the NEXT week's bars."""
    df = _weekly().drop(pd.Timestamp("2026-12-23"))
    paired, pending = pt.split_midweek(df.index, _midweek(PAIRED))
    assert pending == [pd.Timestamp("2026-12-21")]
    assert paired == [(pd.Timestamp("2026-12-14"), pd.Timestamp("2026-12-16")),
                      (pd.Timestamp("2026-12-28"), pd.Timestamp("2026-12-30"))]
    fig = _net_pos(df, midweek=_midweek(PAIRED))
    assert len(_marks(fig, pending=True)) == 3
    # It is not the newest data, so the readout stays one line.
    assert "<br>" not in _readout(fig)


def test_the_axis_makes_room_for_a_mark_past_the_tallest_bar():
    df = _weekly()
    mid = _midweek([PENDING])
    mid.loc[PENDING, const.LARGE_NET] = 400_000
    mid.loc[PENDING, const.COMM_NET] = -400_000
    lo, hi = _net_pos(df, midweek=mid).layout.yaxis.range
    assert lo < -400_000 and hi > 400_000


def test_the_registry_hands_the_pages_midweek_frame_to_the_panel():
    df = _weekly()
    ctx = registry.PlotCtx(fig=_figure(), df=df, row=1, col=1, palette=PALETTE,
                           midweek=_midweek(PAIRED))
    fig = registry.REGISTRY["net_pos"].build(ctx)
    assert len(_marks(fig)) == 3
    plain = registry.REGISTRY["net_pos"].build(
        registry.PlotCtx(fig=_figure(), df=df, row=1, col=1, palette=PALETTE))
    assert not _marks(plain)


class _Indexer:
    def __init__(self, frame):
        self._frame = frame

    def get_midweek_levels(self, name):
        return self._frame


@cadence.use_cadence(cadence.LATEST)
def test_controls_midweek_levels_answers_none_when_there_is_nothing_to_draw():
    frame = _midweek(PAIRED)
    assert controls.midweek_levels("Gold", indexer=_Indexer(frame)) is frame
    assert controls.midweek_levels("Gold", indexer=_Indexer(_midweek([]))) is None
    assert controls.midweek_levels("Gold", indexer=_Indexer(None)) is None
    assert controls.midweek_levels(None, indexer=_Indexer(frame)) is None
    # A cotmetrics that predates the method: no marks, not an AttributeError.
    assert controls.midweek_levels("Gold", indexer=object()) is None


def test_the_friday_reports_view_shows_no_mid_week_data():
    with cadence.use_cadence(cadence.WEEKLY):
        assert controls.midweek_levels("Gold", indexer=_Indexer(_midweek(PAIRED))) is None
        assert controls.midweek_index("Gold", "52", const.BASIS_RAW, indexer=object()) is None


# --- the provisional point on the Positioning Index --------------------------------

IDX_COLS = (const.COMMS_IDX, const.LRG_IDX, const.SML_IDX)


def _weekly_index(n=60, seed=8):
    df = _weekly(n)
    rng = np.random.default_rng(seed)
    for col in IDX_COLS:
        df[col] = rng.integers(0, 101, n).astype(float)
    df[const.CLOSING_PRICE] = rng.uniform(1_000, 2_000, n)
    return df


def _midweek_index(dates, values=(97.0, 4.0, 12.0)):
    frame = pd.DataFrame(index=pd.DatetimeIndex(dates, name=const.DATE))
    for col, value in zip(IDX_COLS, values):
        frame[col] = value
    return frame


def _index(df, midweek=None, **kw):
    return pt.get_index_plot(_figure(), df, *IDX_COLS, 1, 1, PALETTE,
                             show_price=False, midweek=midweek, **kw)


def _provisional(fig, links=False):
    return [t for t in fig.data if pt.PROVISIONAL_SUFFIX in (t.name or "")
            and ("(link)" in t.name) == links]


def test_no_provisional_index_draws_the_panel_exactly_as_before():
    df = _weekly_index()
    plain = _index(df)
    # None, no rows, and a Monday the weekly row has already superseded.
    for midweek in (None, _midweek_index([]), _midweek_index(PAIRED)):
        assert _index(df, midweek=midweek).to_json() == plain.to_json()


def test_only_the_newest_pending_monday_is_drawn_one_hollow_point_per_group():
    df = _weekly_index()
    fig = _index(df, midweek=_midweek_index(PAIRED + [PENDING]))
    points = _provisional(fig)
    assert len(points) == 3
    for slot, (point, value) in enumerate(zip(points, (97.0, 4.0, 12.0))):
        assert [pd.Timestamp(x) for x in point.x] == [pd.Timestamp(PENDING)]
        assert list(point.y) == [value]
        assert point.mode == "markers"
        assert point.marker.symbol == "circle-open"
        assert point.marker.color == PALETTE[slot]
        assert point.type == "scatter"                    # SVG, above the WebGL lines
        assert point.cliponaxis is False                  # whole at 0 and at 100


def test_each_point_hangs_off_its_own_lines_last_weekly_value_by_a_dotted_link():
    df = _weekly_index()
    fig = _index(df, midweek=_midweek_index([PENDING]))
    for link, col, value in zip(_provisional(fig, links=True), IDX_COLS, (97.0, 4.0, 12.0)):
        assert [pd.Timestamp(x) for x in link.x] == [df.index[-1], pd.Timestamp(PENDING)]
        assert list(link.y) == [df[col].iloc[-1], value]
        assert link.line.dash == pt.PROVISIONAL_DASH
        assert link.hoverinfo == "skip"


def test_provisional_traces_hide_with_their_group_and_stay_out_of_the_legend():
    fig = _index(_weekly_index(), midweek=_midweek_index([PENDING]))
    lines = [t for t in fig.data if t.type == "scattergl"]
    assert [t.legendgroup for t in _provisional(fig)] == [t.legendgroup for t in lines]
    assert not any(t.showlegend for t in _provisional(fig) + _provisional(fig, links=True))


def test_the_weekly_lines_do_not_move():
    df = _weekly_index()
    plain, fig = _index(df), _index(df, midweek=_midweek_index([PENDING]))
    # The three lines are added first, before anything provisional.
    for before, after in zip(plain.data[:3], fig.data[:3]):
        assert after.name == before.name
        assert list(after.x) == list(before.x)
        np.testing.assert_array_equal(after.y, before.y)


def test_a_smoothed_panel_draws_no_provisional_point():
    """Its lines are four-week means; an unsmoothed point off the end would read
    as a jump that is only the missing average."""
    fig = _index(_weekly_index(), midweek=_midweek_index([PENDING]), smooth_indexing=True)
    assert not _provisional(fig) and not _provisional(fig, links=True)


def test_a_missing_leg_is_skipped_not_drawn_at_zero():
    mid = _midweek_index([PENDING])
    mid.loc[PENDING, const.LRG_IDX] = np.nan
    fig = _index(_weekly_index(), midweek=mid)
    assert [t.name for t in _provisional(fig)] == [
        n + pt.PROVISIONAL_SUFFIX for n in (pt.COMM_LABEL, pt.SML_LABEL)]


def test_the_setup_shading_never_reads_the_provisional_point():
    """A provisional 97 / 4 would be a setup on the weekly frame. It must shade
    nothing: the decoration reads the weekly frame alone."""
    import cotmetrics.models as models

    df = _weekly_index()
    for col, value in zip(IDX_COLS, (50.0, 50.0, 50.0)):
        df[col] = value                                   # no weekly setup anywhere
    for flag in (const.POS_IDX_SETUP_LONG, const.POS_IDX_SETUP_SHORT,
                 const.POS_IDX_SETUP_NEAR_LONG, const.POS_IDX_SETUP_NEAR_SHORT):
        df[flag] = 0
    spec = registry.REGISTRY["index"]

    def build(midweek):
        ctx = registry.PlotCtx(fig=_figure(), df=df, row=1, col=1, palette=PALETTE,
                               show_price=False, model=models.for_basis(const.BASIS_RAW),
                               midweek_index=midweek)
        fig = spec.build(ctx) or ctx.fig
        if spec.decorate:
            ctx.fig = fig
            fig = spec.decorate(ctx) or fig
        return fig

    plain, marked = build(None), build(_midweek_index([PENDING], values=(97.0, 4.0, 3.0)))
    assert len(_provisional(marked)) == 3
    assert marked.layout.shapes == plain.layout.shapes
    assert len(marked.data) == len(plain.data) + 6       # the points and links, nothing else


def test_pending_midweek_is_the_newest_row_only_while_it_leads_the_weekly_frame():
    weekly = _weekly().index
    assert pt.pending_midweek(weekly, _midweek_index(PAIRED)) is None
    assert pt.pending_midweek(weekly, None) is None
    assert pt.pending_midweek(weekly[:0], _midweek_index([PENDING])) is None
    got = pt.pending_midweek(weekly, _midweek_index(PAIRED + [PENDING]))
    assert got.name == pd.Timestamp(PENDING)


def test_provisional_text_dates_the_reading_and_says_what_it_is():
    row = pt.pending_midweek(_weekly().index, _midweek_index([PENDING]))
    assert pt.provisional_text(row, IDX_COLS) == "Mon Jan 4 provisional: 97 · 4 · 12"
    row = row.copy()
    row[const.SML_IDX] = np.nan
    assert pt.provisional_text(row, IDX_COLS) is None


class _IndexIndexer:
    def __init__(self, frame):
        self._frame, self.calls = frame, []

    def get_midweek_index(self, name, lookback, basis):
        self.calls.append((name, lookback, basis))
        return self._frame


@cadence.use_cadence(cadence.LATEST)
def test_controls_midweek_index_passes_lookback_and_basis_through():
    frame = _midweek_index([PENDING])
    indexer = _IndexIndexer(frame)
    assert controls.midweek_index("Gold", "52", const.BASIS_OI_NORM, indexer=indexer) is frame
    assert indexer.calls == [("Gold", "52", const.BASIS_OI_NORM)]
    assert controls.midweek_index("Gold", "52", const.BASIS_RAW,
                                  indexer=_IndexIndexer(_midweek_index([]))) is None
    assert controls.midweek_index(None, "52", const.BASIS_RAW, indexer=indexer) is None
    assert controls.midweek_index("Gold", "52", const.BASIS_RAW, indexer=object()) is None


def test_the_provisional_line_is_the_figures_subtitle_not_a_second_title_line():
    """A <br> in a title anchored to the container's top is laid out one line too
    high: the first line was cut off above the figure. The second line is the
    subtitle, and the title text is left exactly as it is without one."""
    from components.plot_layout import get_update_layout_for_plots

    plain = get_update_layout_for_plots(_figure(), 1, 1, "Gold (92)")
    fig = get_update_layout_for_plots(_figure(), 1, 1, "Gold (92)",
                                      main_subtitle="Mon Jan 4 provisional: 97 · 4 · 12")
    assert fig.layout.title.text == plain.layout.title.text == "Gold (92)"
    assert "<br>" not in fig.layout.title.text
    assert fig.layout.title.subtitle.text == "Mon Jan 4 provisional: 97 · 4 · 12"
    assert plain.layout.title.subtitle.text is None


# --- the same marks on Net Position % of OI ---------------------------------------

PCT_COLS = (const.COMM_PCT_OI, const.LARGE_PCT_OI, const.SMALL_PCT_OI)


def _weekly_pct(n=60, seed=11):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(index=_weekly(n).index)
    for col in PCT_COLS:
        df[col] = rng.uniform(-40, 40, n).round(2)
    return df


def _midweek_pct(dates, seed=13):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(index=pd.DatetimeIndex(dates, name=const.DATE))
    for col in PCT_COLS:
        frame[col] = rng.uniform(-40, 40, len(frame)).round(2)
    return frame


def _oi_pct(df, midweek=None):
    return pt.get_open_interest_percent_plot(_figure(), df, 1, 1, PALETTE, midweek=midweek)


def test_pct_of_oi_with_no_midweek_draws_exactly_as_before():
    df = _weekly_pct()
    plain = _oi_pct(df).to_json()
    assert _oi_pct(df, None).to_json() == plain
    assert _oi_pct(df, _midweek_pct([])).to_json() == plain


def test_pct_of_oi_draws_the_same_ticks_and_open_bars_on_its_own_columns():
    df = _weekly_pct()
    mid = _midweek_pct(PAIRED + [PENDING])
    fig = _oi_pct(df, mid)
    ticks, pending = _marks(fig), _marks(fig, pending=True)
    assert len(ticks) == 3 and len(pending) == 3
    for trace, col in zip(ticks, PCT_COLS):
        runs = _segments(trace)
        assert len(runs) == len(PAIRED)
        assert [ys[0] for _, ys in runs] == mid.loc[PAIRED, col].tolist()


def test_pct_of_oi_marks_print_in_percent_not_contracts():
    df = _weekly_pct()
    mid = _midweek_pct(PAIRED + [PENDING])
    fig = _oi_pct(df, mid)
    value = mid.loc[PAIRED[0], const.COMM_PCT_OI]
    assert _marks(fig)[0].text[0].endswith(pt.format_pct(value))
    assert "%" in _marks(fig, pending=True)[0].text[0]
    # The readout's second line is the pending Monday, in the panel's units too.
    second = _readout(fig).split("<br>")[1]
    assert pt.midweek_label(PENDING) in second and "%" in second


def test_a_levels_frame_feeds_both_bar_panels_each_on_its_own_columns():
    """One frame from the indexer carries contracts and percent side by side; each
    panel reads only its own three columns, so neither draws the other's values."""
    levels = _midweek(PAIRED).join(_midweek_pct(PAIRED))
    net = _net_pos(_weekly(), levels)
    pct = _oi_pct(_weekly_pct(), levels)
    assert _segments(_marks(net)[0])[0][1][0] == levels[const.COMM_NET].iloc[0]
    assert _segments(_marks(pct)[0])[0][1][0] == levels[const.COMM_PCT_OI].iloc[0]


# --- mid-week open interest: ticks on a line ---------------------------------------

def _weekly_oi(n=60, seed=17):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(index=_weekly(n).index)
    df[const.OPEN_INTEREST] = (500_000 + rng.uniform(-20_000, 20_000, n).cumsum()).round()
    return df


def _midweek_oi(dates, values=None):
    frame = pd.DataFrame(index=pd.DatetimeIndex(dates, name=const.DATE))
    frame[const.OPEN_INTEREST] = (values if values is not None
                                  else [480_000.0 + 1_000 * i for i in range(len(frame))])
    return frame


def _oi(df, midweek=None, less_spread=None):
    return pt.get_open_interest_plot(_figure(), df, 1, 1, PALETTE,
                                     less_spread=less_spread, midweek=midweek)


def _oi_readout(fig):
    return next((a.text for a in fig.layout.annotations
                 if a.name == "open_interest_readout"), None)


def _oi_mark(fig, kind):
    """kind: '' for the ticks, ' (link)' or ' (pending)'."""
    name = pt.OI_NAME + pt.MIDWEEK_NAME_SUFFIX + kind
    return next((t for t in fig.data if t.name == name), None)


def test_open_interest_with_no_midweek_draws_exactly_as_before():
    df = _weekly_oi()
    plain = _oi(df).to_json()
    assert _oi(df, None).to_json() == plain
    assert _oi(df, _midweek_oi([])).to_json() == plain
    assert _oi_readout(_oi(df)) is None


def test_the_weekly_open_interest_line_does_not_move():
    df = _weekly_oi()
    plain = _oi(df).data[0]
    marked = _oi(df, _midweek_oi(PAIRED + [PENDING])).data[0]
    assert marked.name == plain.name == pt.OI_NAME
    np.testing.assert_array_equal(np.asarray(marked.x), np.asarray(plain.x))
    np.testing.assert_array_equal(np.asarray(marked.y, dtype=float),
                                  np.asarray(plain.y, dtype=float))


def test_each_past_monday_is_a_short_tick_on_its_own_date():
    df = _weekly_oi()
    mid = _midweek_oi(PAIRED)
    ticks = _oi_mark(_oi(df, mid), "")
    runs = _segments(ticks)
    assert len(runs) == len(PAIRED)
    half = pd.Timedelta(days=pt.MIDWEEK_LINE_TICK_DAYS) / 2
    for (xs, ys), date in zip(runs, PAIRED):
        snap = pd.Timestamp(date)
        # Centred on Monday itself, not moved onto the week's Wednesday point.
        assert [pd.Timestamp(x) for x in xs] == [snap - half, snap + half]
        assert ys == [mid.at[snap, const.OPEN_INTEREST]] * 2
    # Neighbouring marks never touch, and a tick stops short of its week's point.
    assert pd.Timedelta(days=pt.MIDWEEK_LINE_TICK_DAYS) < pd.Timedelta(days=5)
    assert pd.Timestamp(PAIRED[0]) + half < pd.Timestamp("2026-12-16")
    assert ticks.line.color == pt.MIDWEEK_INK


def test_a_monday_ahead_of_the_line_is_a_hollow_point_on_a_dotted_link():
    df = _weekly_oi()
    mid = _midweek_oi(PAIRED + [PENDING])
    fig = _oi(df, mid)
    point, link = _oi_mark(fig, " (pending)"), _oi_mark(fig, " (link)")
    value = mid[const.OPEN_INTEREST].iloc[-1]
    assert [pd.Timestamp(x) for x in point.x] == [pd.Timestamp(PENDING)]
    assert list(point.y) == [value]
    assert point.marker.symbol == "circle-open"
    # The link runs from the line's own last weekly point to the Monday.
    assert [pd.Timestamp(x) for x in link.x] == [df.index[-1], pd.Timestamp(PENDING)]
    assert list(link.y) == [df[const.OPEN_INTEREST].iloc[-1], value]
    assert link.line.dash == pt.PROVISIONAL_DASH
    # Only the pending Monday is a point: the three past ones stay ticks.
    assert len(_segments(_oi_mark(fig, ""))) == len(PAIRED)


def test_no_pending_point_once_the_weekly_report_is_out():
    fig = _oi(_weekly_oi(), _midweek_oi(PAIRED))
    assert _oi_mark(fig, " (pending)") is None and _oi_mark(fig, " (link)") is None
    assert _oi_readout(fig) is None


def test_open_interest_marks_hide_with_the_open_interest_legend_entry():
    fig = _oi(_weekly_oi(), _midweek_oi(PAIRED + [PENDING]))
    for kind in ("", " (link)", " (pending)"):
        trace = _oi_mark(fig, kind)
        assert trace.legendgroup == fig.data[0].legendgroup == "open interest"
        assert trace.showlegend is False


def test_the_pending_monday_is_dated_on_a_second_readout_line():
    df = _weekly_oi()
    mid = _midweek_oi(PAIRED + [PENDING])
    first, second = _oi_readout(_oi(df, mid)).split("<br>")
    # With no excluding-spreads line the first line is the weekly total alone.
    assert pt.format_net(round(df[const.OPEN_INTEREST].iloc[-1])) in first
    assert "excluding spreads" not in first
    assert pt.midweek_label(PENDING) in second
    assert pt.format_net(round(mid[const.OPEN_INTEREST].iloc[-1])) in second


def test_the_excluding_spreads_readout_keeps_its_first_line():
    df = _weekly_oi()
    less = df[const.OPEN_INTEREST] * 0.8
    plain = _oi_readout(_oi(df, less_spread=less))
    marked = _oi_readout(_oi(df, _midweek_oi(PAIRED + [PENDING]), less_spread=less))
    assert "<br>" not in plain
    assert marked.split("<br>")[0] == plain
    # The excluding-spreads line has no mid-week mark: the frame does not carry it.
    fig = _oi(df, _midweek_oi(PAIRED + [PENDING]), less_spread=less)
    assert sum(pt.MIDWEEK_NAME_SUFFIX in (t.name or "") for t in fig.data) == 3


def test_the_open_interest_axis_makes_room_for_a_mark_off_the_line():
    df = _weekly_oi()
    top = float(df[const.OPEN_INTEREST].max())
    plain = _oi(df).layout.yaxis.range
    fig = _oi(df, _midweek_oi([PENDING], values=[top * 1.5]))
    assert fig.layout.yaxis.range[1] > top * 1.5 > plain[1]


def test_a_frame_without_open_interest_draws_no_marks():
    df = _weekly_oi()
    assert _oi(df, _midweek([PENDING])).to_json() == _oi(df).to_json()


def test_the_registry_hands_the_midweek_frame_to_every_raw_level_panel():
    assert registry.MIDWEEK_LEVEL_PLOTS == ("net_pos", "open_interest", "oi_pct")
    levels = (_midweek(PAIRED + [PENDING]).join(_midweek_pct(PAIRED + [PENDING]))
              .join(_midweek_oi(PAIRED + [PENDING])))
    df = _weekly().join(_weekly_pct()).join(_weekly_oi())
    for key in registry.MIDWEEK_LEVEL_PLOTS:
        ctx = registry.PlotCtx(fig=_figure(), df=df, row=1, col=1, palette=PALETTE,
                               midweek=levels)
        fig = registry.REGISTRY[key].build(ctx)
        assert any(pt.MIDWEEK_NAME_SUFFIX in (t.name or "") for t in fig.data), key
        ctx = registry.PlotCtx(fig=_figure(), df=df, row=1, col=1, palette=PALETTE)
        fig = registry.REGISTRY[key].build(ctx)
        assert not any(pt.MIDWEEK_NAME_SUFFIX in (t.name or "") for t in fig.data), key
