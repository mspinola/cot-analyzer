"""The retail social collector: storing polls, and turning a week of them into stances."""
import datetime as dt

import pytest

import retail_social as rs

WEEK = dt.date(2026, 12, 16)


@pytest.fixture
def con(tmp_path):
    return rs.connect(tmp_path / "rs.sqlite")


def _ape(ticker, mentions, upvotes=1, name=None):
    return {"ticker": ticker, "name": name or ticker, "rank": 1, "mentions": mentions,
            "upvotes": upvotes}


def _msg(i, sentiment=None, when="2026-12-15T10:00:00Z"):
    ent = {"sentiment": {"basic": sentiment} if sentiment else None}
    return {"id": i, "created_at": when, "entities": ent}


def test_a_later_poll_the_same_day_replaces_that_days_snapshot(con):
    rs.store_ape(con, "2026-12-15", "wallstreetbets", [_ape("NVDA", 10)], "t1")
    rs.store_ape(con, "2026-12-15", "wallstreetbets", [_ape("NVDA", 30)], "t2")
    assert rs.reddit_mentions(con, WEEK)["NVDA"]["mentions"] == 30


def test_a_week_sums_days_and_subreddits_and_ignores_other_weeks(con):
    rs.store_ape(con, "2026-12-10", "wallstreetbets", [_ape("NVDA", 10)], "t")
    rs.store_ape(con, "2026-12-16", "stocks", [_ape("NVDA", 5)], "t")
    rs.store_ape(con, "2026-12-09", "stocks", [_ape("NVDA", 100)], "t")  # previous week
    t = rs.reddit_mentions(con, WEEK)["NVDA"]
    assert t["mentions"] == 15 and t["subs"] == {"wallstreetbets": 10, "stocks": 5}
    assert rs.snapshot_days(con, WEEK) == 2


def test_stocktwits_messages_are_kept_once_and_counted_by_tag(con):
    msgs = [_msg(1, "Bullish"), _msg(2, "Bearish"), _msg(3)]
    assert rs.store_st(con, "SPY", msgs) == 3
    assert rs.store_st(con, "SPY", msgs) == 0
    rs.store_st(con, "SPY", [_msg(4, "Bullish", when="2026-12-01T00:00:00Z")])  # too old
    assert rs.stocktwits_tags(con, WEEK)["SPY"] == {"bull": 1, "bear": 1, "untagged": 1,
                                                    "days": {"2026-12-15"}}


@pytest.mark.parametrize("bull,bear,days,stance", [
    (50, 40, 7, None),    # under 100 tagged posts
    (300, 200, 1, None),  # one day of posts swings with that day's tape
    (650, 350, 7, 0),     # StockTwits' ordinary two-thirds bullish is neutral
    (72, 28, 5, 0),       # 72% bullish is within the neutral band
    (46, 54, 3, -1),      # 46% bullish: leaning bearish, not -2
    (30, 70, 7, -1),      # far off, but under 300 posts caps it at -1
    (90, 210, 7, -2),     # far off with 300 posts
    (290, 10, 7, 2),
])
def test_stocktwits_stance_needs_a_real_sample_and_a_clear_tilt(bull, bear, days, stance):
    assert rs.st_stance(bull, bear, days) == stance


def test_collect_pages_stocktwits_until_it_meets_messages_it_already_has(con, monkeypatch):
    monkeypatch.setattr(rs, "ST_SYMBOLS", {"SPY": "US equities"})
    pages = {None: [_msg(30, "Bullish"), _msg(29)], 28: [_msg(28), _msg(27)]}
    seen = []

    def fetch(url):
        seen.append(url)
        max_id = int(url.split("max=")[1]) if "max=" in url else None
        return {"messages": pages.get(max_id, [])}

    assert rs.collect(con, fetch=fetch, ape=False, pause=0)["st"] == 4
    assert len(seen) == 3  # two pages, then an empty one
    seen.clear()
    pages[None] = [_msg(31), _msg(30, "Bullish")]
    assert rs.collect(con, fetch=fetch, ape=False, pause=0)["st"] == 1
    assert len(seen) == 1  # stopped at a message it already had


def test_collect_reads_apewisdom_pages_and_survives_a_dead_feed(con, monkeypatch):
    monkeypatch.setattr(rs, "SUBREDDITS", ["wallstreetbets", "gone"])

    def fetch(url):
        if "/gone/" in url:
            return None
        return {"pages": 1, "results": [_ape("SPY", 7)]}

    now = dt.datetime(2026, 12, 15, 23, 50, tzinfo=dt.timezone.utc)
    assert rs.collect(con, now=now, fetch=fetch, stocktwits=False, pause=0)["ape"] == 1
    assert rs.reddit_mentions(con, WEEK)["SPY"]["mentions"] == 7


def test_summary_gives_stance_rows_bullets_and_tables(con):
    for day in ("2026-12-12", "2026-12-13", "2026-12-14"):
        rs.store_ape(con, day, "wallstreetbets",
                     [_ape("NVDA", 100), _ape("SOXL", 30), _ape("SOXS", 2), _ape("GME", 40)], "t")
    rs.store_ape(con, "2026-12-08", "wallstreetbets", [_ape("GME", 10)], "t")
    days = ["2026-12-12T10:00:00Z", "2026-12-13T10:00:00Z", "2026-12-14T10:00:00Z"]
    rs.store_st(con, "SPY", [_msg(i, "Bullish", when=days[i % 3]) for i in range(60)]
                + [_msg(1000 + i, "Bearish", when=days[i % 3]) for i in range(60)])
    out = rs.summarize(con, WEEK)

    rows = {(r["source"], r["asset"]): r["stance"] for r in out["stances"]}
    assert rows[("Reddit (WSB, r/stocks, r/investing)", "AI / semis")] == 2  # 90 vs 6
    assert rows[("StockTwits", "US equities")] == -1                         # 50% bullish over 3 days
    assert all(r["group"] == "Retail social" and r["fade"] is False for r in out["stances"])
    # every stance is an integer the page accepts
    assert all(isinstance(r["stance"], int) and -2 <= r["stance"] <= 2 for r in out["stances"])

    top = out["details"][0]
    assert top["title"] == "Reddit: most-mentioned tickers"
    assert top["rows"][0][0] == "NVDA"
    assert {r[0]: r[4] for r in top["rows"]}["GME"] == "+1100%"
    assert any(b.startswith("Rising on Reddit: GME") for b in out["bullets"])
    assert out["coverage"]["reddit_days"] == 3


def test_wallstreetbets_is_shown_apart_from_the_investor_subs(con):
    rs.store_ape(con, "2026-12-15", "wallstreetbets", [_ape("NVDA", 90), _ape("GME", 5)], "t")
    rs.store_ape(con, "2026-12-15", "investing", [_ape("VOO", 8), _ape("NVDA", 2)], "t")
    out = rs.summarize(con, WEEK)
    split = next(d for d in out["details"] if d["title"].startswith("Reddit: WallStreetBets"))
    assert split["rows"][0] == ["1", "NVDA", "90", "VOO", "8"]
    assert split["rows"][1] == ["2", "GME", "5", "NVDA", "2"]
    assert any(b.startswith("WallStreetBets: 90% of Reddit mentions") for b in out["bullets"])


def test_an_empty_week_still_summarizes(con):
    out = rs.summarize(con, WEEK)
    assert out["stances"] == [] and out["coverage"]["reddit_mentions"] == 0


def test_the_cli_writes_the_week_file(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "rs_cli", Path(__file__).resolve().parent.parent / "scripts" / "retail_social.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    assert cli.main(["--db", str(tmp_path / "x.sqlite"), "summarize", "--week", "2026-12-16",
                     "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "2026-12-16.json").exists()


def test_apewisdoms_html_escaped_names_are_stored_plain(con):
    rs.store_ape(con, "2026-12-15", "stocks", [_ape("SPY", 1, name="SPDR S&amp;P 500")], "t")
    assert rs.reddit_mentions(con, WEEK)["SPY"]["name"] == "SPDR S&P 500"


def test_reddit_makes_no_lean_call_on_under_three_days(con):
    rs.store_ape(con, "2026-12-15", "wallstreetbets", [_ape("SOXL", 40), _ape("SOXS", 2)], "t")
    out = rs.summarize(con, WEEK)
    assert out["stances"] == []
    assert not any(b.startswith("Reddit on") for b in out["bullets"])
    lean = next(d for d in out["details"] if d["title"] == "Retail social lean")
    assert ["Reddit, bull vs bear ETF mentions", "AI / semis", "40 vs 2 over 1 day",
            "Too few to call"] in lean["rows"]
