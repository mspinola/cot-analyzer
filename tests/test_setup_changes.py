"""The "changed since the last report" block on the Setups page."""
import cotmetrics.constants as const
import cotmetrics.models as models
import pandas as pd

import viz_config
from components import setup_changes as sc

PALETTE = viz_config.get_palette(None)
MODEL = models.RAW_PF
LB = "52"
COLS = MODEL.leg_columns(LB)


def _frame(rows):
    """{date: (comm, lrg, sml)} as the weekly frame's own gate columns."""
    return pd.DataFrame(list(rows.values()), columns=list(COLS),
                        index=pd.DatetimeIndex(list(rows)))


def _snaps(rows):
    return pd.DataFrame(list(rows.values()),
                        columns=[const.COMMS_IDX, const.LRG_IDX, const.SML_IDX],
                        index=pd.DatetimeIndex(list(rows)))


def _pair(before, now, dates=("2026-12-08", "2026-12-14"), equity=False):
    return sc.last_two(_frame(dict(zip(dates, (before, now)))), None, MODEL, LB, equity)


def _rows(*assets, equity=False):
    return [{"asset": a, "is_equity": equity} for a in assets]


def _text(node):
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (list, tuple)):
        return " ".join(_text(n) for n in node)
    return _text(getattr(node, "children", None))


SETUP, NEAR, OUT = (100, 0, 0), (92, 7, 4), (60, 40, 40)


def test_wednesday_compares_with_the_last_friday_report():
    before, now = _pair(SETUP, NEAR)
    assert (before.date, before.setup) == ("2026-12-08", const.SETUP_BULL)
    assert (now.date, now.setup) == ("2026-12-14", const.SETUP_NEAR_BULL)


def test_friday_compares_with_the_mid_week_report_not_the_friday_before():
    """Monday's snapshot is not a row of the frame any more, and must still be found."""
    frame = _frame({"2026-12-08": OUT, "2026-12-16": OUT})
    before, _ = sc.last_two(frame, _snaps({"2026-12-14": SETUP}), MODEL, LB, False)
    assert (before.date, before.setup) == ("2026-12-14", const.SETUP_BULL)


def test_an_older_mid_week_report_is_not_the_previous_one():
    frame = _frame({"2026-12-08": OUT, "2026-12-16": SETUP, "2026-12-21": OUT})
    before, now = sc.last_two(frame, _snaps({"2026-12-14": NEAR}), MODEL, LB, False)
    assert (before.date, now.date) == ("2026-12-16", "2026-12-21")


def test_a_market_that_left_says_where_it_is_now_and_which_legs_moved_it():
    text = _text(sc.build(_rows("Coffee"), {"Coffee": _pair(SETUP, NEAR)}, PALETTE, MODEL))
    assert "Changed since the Dec 8 report" in text
    assert "No longer set up" in text and "New setups" not in text
    # Non-Reportables moved 0 to 4 and stayed inside the gate, so they are not a reason.
    assert "Comm 100→92, NonComm 0→7, now approaching a bull setup" in text
    assert "NonRept" not in text


def test_a_new_setup_is_listed_as_new():
    text = _text(sc.build(_rows("Silver"), {"Silver": _pair((100, 0, 9), (100, 5, 0))},
                          PALETTE, MODEL))
    assert "New setups" in text and "No longer set up" not in text
    assert "NonRept 9→0" in text and "NonComm" not in text


def test_a_market_that_flipped_is_both():
    text = _text(sc.build(_rows("Corn"), {"Corn": _pair(SETUP, (0, 100, 100))},
                          PALETTE, MODEL))
    assert "now a bear setup" in text and "was a bull setup" in text


def test_the_approaching_line_follows_the_switch():
    pairs = {"Gold": _pair(NEAR, OUT), "Heating Oil": _pair(OUT, NEAR)}
    rows = _rows("Gold", "Heating Oil")
    shown = _text(sc.build(rows, pairs, PALETTE, MODEL, show_near=True))
    assert "no longer: Gold; new: Heating Oil" in shown
    assert "No market reached or left its gate." in shown
    assert "Gold" not in _text(sc.build(rows, pairs, PALETTE, MODEL, show_near=False))


def test_a_filtered_out_market_is_not_reported_as_gone():
    pairs = {"Coffee": _pair(SETUP, OUT), "Corn": _pair(OUT, OUT)}
    assert "Coffee" not in _text(sc.build(_rows("Corn"), pairs, PALETTE, MODEL))


def test_a_market_not_on_both_reports_is_left_out():
    pairs = {"Corn": _pair(OUT, OUT),
             "Lumber": _pair(SETUP, OUT, dates=("2026-12-01", "2026-12-08")),
             "Cocoa": _pair(SETUP, OUT, dates=("2026-12-01", "2026-12-14"))}
    _, changes = sc.compare(_rows(*pairs), pairs, MODEL)
    assert changes == []


def test_nothing_to_compare_draws_nothing():
    assert sc.build(_rows("Corn"), {}, PALETTE, MODEL) is None
    assert sc.build([], {"Corn": _pair(OUT, OUT)}, PALETTE, MODEL) is None
    one = sc.last_two(_frame({"2026-12-14": OUT}), None, MODEL, LB, False)
    assert sc.build(_rows("Corn"), {"Corn": one}, PALETTE, MODEL) is None


def test_an_equity_names_commercials_only():
    """Equity gates read Commercials alone, so a speculator leg is never the reason."""
    before, now = _pair((100, 50, 50), (80, 0, 0), equity=True)
    assert before.setup == const.SETUP_BULL
    assert sc.deciding_legs(before, now, MODEL, True) == ("comm",)
