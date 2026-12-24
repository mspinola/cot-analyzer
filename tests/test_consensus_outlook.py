"""The outlook page: what counts toward the median, what is a move, and the ledger's gate."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

import consensus_outlook as ol

REPO = Path(__file__).resolve().parent.parent
# Loaded by path: with scripts/ on sys.path, scripts/retail_social.py would shadow
# src/retail_social.py for every test after this one.
_spec = importlib.util.spec_from_file_location(
    "consensus_check", REPO / "scripts" / "consensus_check.py")
consensus_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(consensus_check)

SPX = {"id": "spx", "name": "S&P 500", "axis": "Index", "now": 7000, "now_date": "2027-01-03",
       "fmt": "{:,.0f}", "flat": 100, "shift": 100, "up": "Higher", "down": "Lower"}


def _call(source, value, date="2026-12-20", **kw):
    return dict(metric="spx", source=source, date=date, value=value,
                url="https://example.com/", **kw)


def _doc(*calls, **kw):
    return {"schema": 1, "year": 2027, "updated": "2027-01-03", "summary": "Up <a bit>.",
            "metrics": [SPX], "kinds": {"Poll": "poll"}, "calls": list(calls), **kw}


def test_the_median_counts_each_houses_newest_call_and_no_polls():
    doc = _doc(_call("A", 9000, "2026-12-01"), _call("A", 8000), _call("B", 7050),
               _call("C", 6000), _call("Poll", 9900))
    c = ol.consensus(doc, SPX)
    assert (c["n"], c["median"], c["low"], c["high"]) == (3, 7050, 6000, 8000)
    assert (c["up"], c["flat"], c["down"]) == (1, 1, 1)


def test_full_year_averages_and_old_calls_are_shown_but_not_counted():
    doc = _doc(_call("A", 8000), _call("Avg", 8100, basis="full-year average"),
               _call("Old", 8200, "2026-09-01"),
               _call("Kept", 8300, "2026-09-01", confirmed="2026-12-30"))
    rows = {c["source"]: c for c in ol.current(doc, SPX)}
    assert {s for s, c in rows.items() if c["counted"]} == {"A", "Kept"}
    assert rows["Old"]["stale"] and not rows["Avg"]["stale"]


def test_a_move_needs_two_numbers_a_real_change_and_a_recent_date():
    doc = _doc(_call("Cut", 8200, "2026-12-01"), _call("Cut", 7700, "2027-01-02"),
               _call("Small", 8000, "2026-12-01"), _call("Small", 8050),
               _call("Told", 8200, was=9000),
               _call("Long ago", 8200, "2026-10-01", was=9000), _call("First", 8500))
    got = [(m["source"], m["was"], m["now"], m["way"], m["new"]) for m in ol.moves(doc)]
    assert got == [("Cut", "8,200", "7,700", "Lower", True),
                   ("Told", "9,000", "8,200", "Lower", False)]


def test_a_changed_view_is_a_move_and_a_reworded_one_is_not():
    def read(source, date, lean):
        return {"topic": "US dollar", "source": source, "date": date, "lean": lean,
                "view": "v", "url": "https://example.com/"}
    doc = _doc(_call("A", 8000), reads=[
        read("X", "2026-12-01", "Up"), read("X", "2027-01-01", "Down"),
        read("Y", "2026-12-01", "Up"), read("Y", "2027-01-01", "Up")])
    assert [(m["source"], m["was"], m["now"]) for m in ol.moves(doc)] == [("X", "Up", "Down")]


def test_a_two_cent_move_in_the_euro_is_not_lost_to_float_error():
    eur = dict(SPX, fmt="${:.2f}", shift=0.02)
    doc = dict(_doc(_call("A", 1.14, was=1.16)), metrics=[eur])
    assert len(ol.moves(doc)) == 1


def test_a_month_alone_is_its_last_day():
    assert ol.day("2026-11").isoformat() == "2026-11-30"


def test_the_page_escapes_text_and_draws_uncounted_calls_hollow():
    out = ol.render(_doc(_call("A <b>", 8000), _call("Old", 8200, "2026-09-01")), "", "")
    assert "Up &lt;a bit&gt;." in out and "A &lt;b&gt;" in out
    assert out.count('<i class="off"') == 1


def test_the_summary_chart_marks_the_middle_half_only_with_enough_houses():
    few = [_call(f"H{i}", 7500 + 100 * i) for i in range(4)]
    assert ol.consensus(_doc(*few), SPX)["middle"] is None
    glance = ol._glance(_doc(*few), [])
    assert 'class="all" style="left:62.' in glance and 'class="half" style' not in glance
    more = few + [_call("H4", 7900)]
    assert ol.consensus(_doc(*more), SPX)["middle"] == (7600, 7800)
    assert 'class="half" style' in ol._glance(_doc(*more), [])


def test_dots_that_would_overlap_are_stacked():
    calls = ol.current(_doc(_call("A", 7500), _call("B", 7505), _call("C", 8000)), SPX)
    strip = ol._strip(SPX, calls)
    assert strip.count("bottom:4px") == 2 and strip.count("bottom:15px") == 1


def test_a_forecast_equal_to_today_still_draws():
    assert "7,000–7,000" in ol.render(_doc(_call("A", 7000)), "", "")


def test_the_page_says_when_todays_levels_were_read():
    assert "Jan 3 close" in ol.render(_doc(_call("A", 8000)), "", "")


@pytest.mark.parametrize("change, message", [
    ({"date": "2027-02-01"}, "after `updated`"),
    ({"value": "8000"}, "not a number"),
    ({"basis": "someday"}, "basis"),
    ({"url": "http://x"}, "https"),
    ({"metric": "nope"}, "known metric"),
    ({"low": 8100, "high": 8200}, "around value"),
])
def test_the_checker_refuses_a_bad_call(tmp_path, change, message):
    folder = tmp_path / "outlook"
    folder.mkdir()
    path = folder / "2027.json"
    good = _doc(_call("A", 8000))
    good["summary"] = "Up a bit."
    path.write_text(json.dumps(good))
    assert consensus_check.check_outlook(path) == ([], [])
    bad = copy.deepcopy(good)
    bad["calls"][0].update(change)
    path.write_text(json.dumps(bad))
    assert any(message in e for e in consensus_check.check_outlook(path)[0])


def test_the_committed_outlooks_pass_and_are_published(tmp_path, monkeypatch):
    import consensus_page as cp
    monkeypatch.delenv("CONSENSUS_DIR", raising=False)
    files = sorted((REPO / "consensus" / "outlook").glob("*.json"))
    assert files
    for f in files:
        assert consensus_check.check_outlook(f)[0] == []
    written = cp.write_site(tmp_path)
    name = f"outlook-{files[-1].stem}.html"
    assert name in written
    assert f'href="{name}"' in written["index.html"].read_text(encoding="utf-8")


def test_a_sign_can_carry_dollar_index_positioning(tmp_path):
    cot = {"date": "2026-12-30", "net": 17617, "low": -16347, "high": 22499, "pct": 94}
    sig = {"title": "T", "intro": "I", "rows": [
        {"sign": "Crowded", "now": "BofA says so", "status": "yes", "cot": cot}]}
    assert "net long 17,617 dollar index contracts, higher than 94%" in ol._signals(sig)
    path = tmp_path / "2027.json"

    def check(**change):
        sig["rows"][0]["cot"] = {**cot, **change}
        path.write_text(json.dumps(_doc(_call("A", 8000), signals=sig, summary="Up.")))
        return consensus_check.check_outlook(path)

    assert check() == ([], [])
    assert "between low and high" in check(net=30000)[0][0]
    assert "after `updated`" in check(date="2027-01-04")[0][0]
    assert "newer CFTC report" in check(date="2026-12-16")[1][0]
