"""The year page: the year's arithmetic, and what the page says and leaves out. Store-free."""
import re

import pandas as pd
import pytest

from components import nasdaq_news as news
from components import year_page as w
from routing import external_page_path

DAYS = pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05", "2026-01-30", "2026-02-02", "2026-02-03"])


def frame(closes, days=DAYS):
    c = pd.Series(closes, index=days, dtype=float)
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c})


Y = w.year_of(frame([100, 110, 121, 99, 108.9, 98.01]), 2026)


def test_the_year_starts_from_last_year_s_close():
    assert Y.base == 100 and Y.days[0] == "2026-01-02" and Y.change == pytest.approx(-0.0199)
    assert w.moves(Y)[0] == pytest.approx(0.10)


def test_a_year_needs_its_bars_and_a_close_before_them():
    assert w.year_of(frame([1] * 6), 2027) is None
    assert w.year_of(frame([1] * 6), 2025) is None
    assert w.year_of(None, 2026) is None


def test_months_compound_to_the_year():
    got = dict(w.by_month(Y))
    assert got == {1: pytest.approx(-0.01), 2: pytest.approx(-0.01)}
    assert (1 + got[1]) * (1 + got[2]) - 1 == pytest.approx(Y.change)


def test_the_biggest_fall_and_the_longest_streak():
    fall, peak, trough = w.drawdown(Y)
    assert (fall, peak, trough) == (pytest.approx(98.01 / 121 - 1), "2026-01-05", "2026-02-03")
    assert w.streak(Y) == (2, "2026-01-05")
    down = w.year_of(frame([100, 90, 80, 70, 60, 50]), 2026)
    assert w.drawdown(down) == (pytest.approx(-0.5), None, "2026-02-03") and w.streak(down) == (0, None)


@pytest.mark.parametrize("year, last", [(2026, "2026-12-31"), (2027, "2027-12-31"), (2028, "2028-12-29")])
def test_the_year_s_last_session(year, last):
    assert w.last_session(year) == last


def page(monkeypatch, y=Y, **kw):
    monkeypatch.setattr(news, "NOTES", (
        news.Note("2026-01-05", "A high", "It was.", news.NEWS, news.HIGH),
        news.Note("2026-02-02", "A <mood>", "Talk.", news.STORY)))
    return w.render(2026, y, {"SPY": Y, "GLD": Y}, "#0f0", "#f00", **kw)


def test_every_note_is_numbered_on_the_chart_and_in_the_list(monkeypatch):
    got = page(monkeypatch, checked="2026-02-03")
    assert re.findall(r'href="#(note-\d+)"', got) == re.findall(r'<li id="(note-\d+)"', got) == ["note-1", "note-2"]
    assert "A &lt;mood&gt;" in got and "No headline" in got
    assert "News checked through Feb 3, 2026" in got


def test_the_page_says_it_is_unfinished_until_the_last_session(monkeypatch):
    assert "So far, through Feb 3, 2026" in page(monkeypatch)
    days = DAYS[:-1].append(pd.DatetimeIndex(["2026-12-31"]))
    assert "So far" not in page(monkeypatch, w.year_of(frame([100, 110, 121, 99, 108.9, 98.01], days), 2026))


def test_a_market_not_read_is_left_out_and_no_qqq_is_no_page(monkeypatch):
    got = page(monkeypatch)
    assert "Gold" in got and "Bitcoin" not in got
    with pytest.raises(ValueError):
        w.render(2026, None, {}, "#0f0", "#f00")


def test_the_page_carries_its_caveats_and_uses_funds_only(monkeypatch):
    got = page(monkeypatch)
    for said in ("leave dividends out", "Context, not signal", "not what caused the move"):
        assert said in got
    assert {s for s, _ in w.MARKETS} == {"SPY", "DIA", "IWM", "EFA", "GLD", "USO", "TLT", "IBIT", "UUP", "JNK"}
    assert "@page" in got and "\u2014" not in got


def test_the_change_is_given_with_dividends_too(monkeypatch):
    # The total return leads and the price change is the small line; a fund that paid
    # none says so there, and one whose dividends are unknown shows the price change alone.
    paid, none = Y._replace(total=0.01), Y._replace(total=Y.change)
    assert '<span>Total return</span><b class="up">+1.0%</b>' in w.returns(paid)
    assert w.price_line(paid) == f"Price {w._pct(Y.change)}"
    assert "<span>Total return</span>" in w.returns(none) and w.price_line(none) == "No dividends"
    assert "<span>Price</span>" in w.returns(Y) and w.price_line(Y) == ""
    got = page(monkeypatch, paid)
    assert '<b class="up">+1.0%</b>' in got and f"{w.SYMBOL} price {w._pct(Y.change)}" in got


def test_a_payout_the_vendor_missed_is_added_once(monkeypatch):
    monkeypatch.setattr(w, "MISSED", {"UUP": {"2026-02-02": 9.9}})
    f = frame([100, 110, 121, 99, 90, 90]).assign(Dividends=0.0)
    assert w.change_with_dividends("SPY", f, f, 2026) == pytest.approx(-0.10)
    assert w.change_with_dividends("UUP", f, f, 2026) == pytest.approx(0.90 / 0.90 - 1)
    recorded = f.assign(Dividends=[0, 0, 0, 0, 9.9, 0])
    assert w.change_with_dividends("UUP", recorded, f, 2026) == pytest.approx(-0.10)
    assert w.change_with_dividends("UUP", None, None, 2026) is None


def test_every_note_is_named_on_the_chart_and_no_two_names_overlap():
    days = pd.bdate_range("2025-12-31", "2026-12-31")
    y = w.year_of(frame([100 + 10 * ((i // 20) % 2) + i % 7 for i in range(len(days))], days), 2026)
    # Three crowded weeks: a story every other session, as a wild month has.
    notes = [news.Note(d, f"A story {i}", "It was.", news.NEWS, news.HIGH if i % 3 == 0 else None)
             for i, d in enumerate(y.days[200:220:2])]
    got = w.chart(y, notes)
    assert all(f"</tspan> {n.label}<" in got for n in notes)
    boxes = [tuple(map(float, b)) for b in
             re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', got)]
    assert len(boxes) == len(notes)
    for i, (x, y0, wide, tall) in enumerate(boxes):
        assert x >= 0 and x + wide <= w.W and y0 >= 0 and y0 + tall <= w.H - w.BOTTOM
        assert not any(x < u + p and u < x + wide and y0 < v + q and v < y0 + tall for u, v, p, q in boxes[:i])
    assert got == w.chart(y, notes)


def test_the_published_page_is_counted():
    assert external_page_path(w.FILE.removesuffix(".html")) == "/" + w.FILE.removesuffix(".html")
