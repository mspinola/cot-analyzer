"""The crowd board's window rule (`tape_context.window_index_frame`).

What is worth pinning is the part that can silently come apart between the board and
the Market Internals page, which both score on it: windows of weeks + 1 reports, full
history with the two-year floor, and the latest view counting the reports a Friday
release replaced.
"""
import cotmetrics.constants as const
import numpy as np
import pandas as pd

import components.board_traces as bt
import components.tape_context as tc


def test_window_index_frame_uses_weeks_plus_one_observations_and_the_history_floor():
    idx = pd.date_range("2020-01-07", periods=300, freq="7D")
    s = pd.Series(np.random.default_rng(0).normal(size=300), index=idx)
    out = tc.window_index_frame(s)

    assert list(out.columns) == list(bt.WINDOW_LABELS) + ["move"]
    # 13-week window: 14 observations, so the 14th row is the first with a value.
    assert out["3M"].iloc[:13].isna().all() and out["3M"].notna().iloc[13]
    assert out["12M"].iloc[:52].isna().all() and out["12M"].notna().iloc[52]
    # Full history: the two-year floor, then an expanding window.
    floor = tc.FULL_HISTORY_MIN_WEEKS
    assert out["Full"].iloc[:floor - 1].isna().all() and out["Full"].notna().iloc[floor - 1]
    assert out.attrs["history_weeks"] == 300
    assert out.attrs["start"] == "2020-01-07"
    assert out["move"].equals(out["12M"] - out["12M"].shift(const.MOMENTUM_PERIOD))


def test_a_markets_windows_count_the_reports_its_rows_replaced():
    """The latest view: `superseded` is the Monday a Friday report replaced, and the
    board's 6M and 12M columns are then the index the frame prints for 26 and 52 weeks."""
    from cotdata.cot import SEMIWEEKLY_FROM
    from cotmetrics import indicators
    idx = pd.DatetimeIndex(list(pd.date_range(end="2026-12-08", periods=299, freq="7D"))
                           + [pd.Timestamp("2026-12-16")])
    s = pd.Series(np.random.default_rng(2).normal(size=300), index=idx)
    monday = pd.Series([s.min() - 1.0], index=pd.DatetimeIndex(["2026-12-14"]))
    out, plain = tc.window_index_frame(s, superseded=monday), tc.window_index_frame(s)

    # Nothing before the replaced report's own week moves, on any window.
    pd.testing.assert_frame_equal(out.iloc[:-1][list(bt.WINDOW_LABELS)],
                                  plain.iloc[:-1][list(bt.WINDOW_LABELS)])
    for label, weeks in zip(bt.WINDOW_LABELS, bt.WINDOW_WEEKS):
        assert out[label].iloc[-1] > plain[label].iloc[-1], label   # a lower low, a higher read
        if weeks is not None:
            frame_index = indicators.every_report_range_pct(
                indicators.rolling_cot_index(s.reset_index(drop=True), weeks),
                idx, s, monday, weeks, SEMIWEEKLY_FROM)
            assert round(out[label].iloc[-1]) == frame_index.iloc[-1]
    assert out.attrs == plain.attrs
