"""The Legacy split heatmap: what it draws from the rows cotmetrics hands it."""

import cotmetrics.categories as categories
import pandas as pd

import components.legacy_split as ls
import viz_config

PALETTE = viz_config.get_palette(sorted(viz_config.get_palette_names())[0])
KEYS = [k for k, _ in ls.category_columns(categories.REPORT_TFF)]


def _row(name, shares, fit, asset_class="Currencies"):
    return {"name": name, "symbol": name[:2], "asset_class": asset_class,
            "weeks": 300, "start": pd.Timestamp("2021-01-05"),
            "end": pd.Timestamp("2026-12-01"),
            "shares": dict(zip(KEYS, shares)), "fit": fit,
            "reliable": fit >= categories.LEGACY_SHARE_MIN_FIT}


ROWS = [_row("Australian Dollar", [1.0, 0.32, 0.07, 0.4], 0.86),
        _row("Two Year Note", [1.0, 0.84, 0.44, 0.68], 0.32, "Fixed Income")]


def test_columns_are_the_reportable_categories_then_the_fit():
    fig = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE)
    assert categories.NONREPORTABLE_KEY not in KEYS
    assert list(fig.data[0].x) == [
        "Dealer/<br>Intermediary", "Asset<br>Manager", "Leveraged<br>Funds",
        "Other<br>Reportable", ls.FIT_LABEL]


def test_first_row_is_drawn_at_the_top():
    fig = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE)
    assert "Two Year Note" in fig.data[0].y[0], "plotly's first y is the bottom"
    assert "Australian Dollar" in fig.data[0].y[-1]


def test_a_split_that_does_not_hold_is_grey_and_keeps_its_numbers():
    solid, grey = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE).data
    weak, strong = 0, 1                      # y order is reversed
    assert all(v is None for v in solid.z[weak]), "no confident colour on a weak fit"
    assert list(solid.z[strong][:4]) == [1.0, 0.32, 0.07, 0.4]
    assert list(grey.text[weak]) == ["1.00", "0.84", "0.44", "0.68", "32%"]
    assert list(grey.text[strong]) == ["", "", "", "", "86%"]


def test_the_scale_runs_from_the_non_commercial_colour_to_the_commercial_one():
    solid = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE).data[0]
    assert solid.colorscale[0][1] == PALETTE[1] and solid.colorscale[-1][1] == PALETTE[0]
    assert (solid.zmin, solid.zmax) == (0, 1)


def test_the_pages_market_is_marked():
    fig = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE,
                                selected="Australian Dollar")
    labels = list(fig.data[0].y)
    assert labels[-1].startswith(ls.SELECTED_MARK) and "<b>" in labels[-1]
    assert not labels[0].startswith(ls.SELECTED_MARK)


def test_window_control_values():
    assert ls.window_weeks(ls.WINDOW_ALL) is None and ls.window_weeks(None) is None
    assert ls.window_weeks("156") == 156
    assert ls.window_weeks("nonsense") is None
    title = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE,
                                  window="156").layout.title.text
    assert "3 years" in title


def test_height_grows_with_the_number_of_markets():
    one = ls.build_split_figure(ROWS[:1], categories.REPORT_TFF, PALETTE).layout.height
    two = ls.build_split_figure(ROWS, categories.REPORT_TFF, PALETTE).layout.height
    assert two - one == ls.ROW_HEIGHT


def test_an_identical_exact_split_is_a_sentence_not_a_grid():
    keys = [k for k, _ in ls.category_columns(categories.REPORT_DISAGG)]
    rows = [{"name": n, "symbol": n, "asset_class": "Metals", "weeks": 300,
             "start": pd.Timestamp("2021-01-05"), "end": pd.Timestamp("2026-12-01"),
             "shares": dict(zip(keys, [1.0, 1.0, 0.0, 0.0])), "fit": 1.0,
             "reliable": True} for n in ("Gold", "Silver")]
    text = ls.fixed_split(rows, categories.REPORT_DISAGG)
    assert "Producer/Merchant plus Swap Dealers" in text
    assert "Managed Money plus Other Reportable" in text and "all 2 markets" in text
    assert ls.fixed_split(ROWS, categories.REPORT_TFF) is None, "TFF varies by market"
    assert ls.fixed_split([], categories.REPORT_DISAGG) is None
