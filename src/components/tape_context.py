"""The crowd board's window rule, shared with the Market Internals page.

This module used to build the board's tape-context block: four ETF ratios scored on
the board's own windows and drawn under the markets. That block was taken off the
home board and out of the weekly email on 2026-12-07 (cot-analyzer #271, #272), and
its reads were removed after it. What is left is the one piece both surfaces still
share, `window_index_frame`, which scores any weekly series as a range index over
the board's 13, 26 and 52-week windows and full history.

The module keeps its name because the crowd page and the Market Internals page
import it by this name; nothing about tape context is left in it.
"""

import cotmetrics.constants as const
import pandas as pd
from cotmetrics import indicators

import components.board_traces as board_traces

# Mirrors exposure.windowed_pct_rank's min_periods for the full-history window: a
# rolling window over the whole series IS the expanding window, and a percentile
# over fewer than two years of weekly reports is not one worth printing.
FULL_HISTORY_MIN_WEEKS = 104


def window_index_frame(series, superseded=None):
    """One series' four window-index columns plus the change column.

    The board's data rule, in one place for the board and the Market Internals page.
    Windows are `weeks + 1` observations, the same slice `CotIndexer.process_lookback`
    scores the COT index on; full history is the same function over the whole series
    with a two-year floor. Columns keyed by WINDOW_LABELS, plus "move", the
    MOMENTUM_PERIOD-week change of the 52-week index.

    `superseded` is a market's replaced reports for the same quantity
    (`controls.superseded_series`), and with it the windows are the ones the latest
    view's index is scored on: every report in the lookback, the Monday snapshots a
    Friday report replaced included, so the 6M and 12M columns are the 26- and 52-week
    index the other pages print. None, which is every market on the Friday view, is the row-count rule above and nothing else. The arithmetic is
    cotmetrics' either way (`indicators.every_report_range_index`).
    """
    out = pd.DataFrame(index=series.index)
    for weeks, label in zip(board_traces.WINDOW_WEEKS, board_traces.WINDOW_LABELS):
        min_periods = (min(FULL_HISTORY_MIN_WEEKS, int(series.notna().sum()))
                       if weeks is None else None)
        out[label] = indicators.every_report_range_index(
            series, superseded, weeks, min_periods=min_periods)
    year_label = board_traces.WINDOW_LABELS[2]
    out["move"] = out[year_label] - out[year_label].shift(const.MOMENTUM_PERIOD)
    out.attrs["history_weeks"] = int(series.notna().sum())
    first = series.first_valid_index()
    out.attrs["start"] = first.strftime('%Y-%m-%d') if first is not None else None
    return out
