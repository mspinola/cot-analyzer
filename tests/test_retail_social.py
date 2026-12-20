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
    assert rs.store_st(con, "SPY", msgs, "2026-12-16") == 3
    assert rs.store_st(con, "SPY", msgs, "2026-12-17") == 0   # kept once, first day stands
    rs.store_st(con, "SPY", [_msg(4, "Bullish", when="2026-12-01T00:00:00Z")])  # too old
    assert rs.stocktwits_tags(con, WEEK)["SPY"] == {"bull": 1, "bear": 1, "untagged": 1,
                                                    "days": {"2026-12-16"}}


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
    for d, when in enumerate(days):   # three days of collection
        rs.store_st(con, "SPY", [_msg(d * 100 + i, "Bullish", when=when) for i in range(20)]
                    + [_msg(1000 + d * 100 + i, "Bearish", when=when) for i in range(20)],
                    when[:10])
    out = rs.summarize(con, WEEK)

    rows = {(r["source"], r["asset"]): r["stance"] for r in out["stances"]}
    assert rows[("Reddit (WSB, r/stocks, r/investing)", "AI / semis")] == 2  # 90 vs 6
    assert rows[("StockTwits", "US equities")] == -1                         # 50% bullish over 3 days
    assert all(r["group"] == "Retail social" and "fade" not in r for r in out["stances"])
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


def test_stocktwits_days_are_collection_days_not_post_dates(con):
    """A quiet symbol's first poll returns posts from several days: still one day of
    collection, so no call."""
    old = [_msg(i, "Bullish", when=f"2026-12-{10 + i % 5}T10:00:00Z") for i in range(150)]
    rs.store_st(con, "UUP", old, "2026-12-16")
    assert rs.stocktwits_tags(con, WEEK)["UUP"]["days"] == {"2026-12-16"}
    assert not [r for r in rs.summarize(con, WEEK)["stances"] if r["asset"] == "US dollar"]


def test_a_database_from_before_the_collection_day_column_is_migrated(tmp_path):
    import sqlite3
    path = tmp_path / "old.sqlite"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE st (id INTEGER, symbol TEXT, created_at TEXT, sentiment TEXT, "
                "PRIMARY KEY (id, symbol))")
    raw.execute("INSERT INTO st VALUES (1, 'SPY', '2026-12-15T10:00:00Z', 'Bullish')")
    raw.commit()
    raw.close()
    con = rs.connect(path)
    rs.store_st(con, "SPY", [_msg(2, "Bearish")], "2026-12-17")
    assert rs.stocktwits_tags(con, WEEK)["SPY"]["days"] == {"before-2026-12-16", "2026-12-17"}


def test_reddit_slang_tickers_are_dropped_and_share_classes_merged(con):
    rs.store_ape(con, "2026-12-15", "wallstreetbets",
                 [_ape("DTE", 500), _ape("ET", 300), _ape("GOOG", 40), _ape("GOOGL", 60)], "t")
    m = rs.reddit_mentions(con, WEEK)
    assert "DTE" not in m and "ET" not in m and "GOOG" not in m
    assert m["GOOGL"]["mentions"] == 100


def test_symbols_that_disagree_inside_an_asset_are_named(con):
    rs.store_st(con, "NVDA", [_msg(i, "Bullish" if i % 10 < 8 else "Bearish") for i in range(100)],
                "2026-12-15")
    rs.store_st(con, "SMH", [_msg(1000 + i, "Bullish" if i % 10 < 3 else "Bearish")
                             for i in range(50)], "2026-12-15")
    lean = next(t for t in rs.summarize(con, WEEK)["details"] if t["title"] == "Retail social lean")
    row = next(r for r in lean["rows"] if r[0].startswith("StockTwits") and r[1] == "AI / semis")
    assert "NVDA 80%" in row[2] and "SMH 30%" in row[2]


def test_summary_stance_rows_carry_no_fade_key(con):
    rs.store_st(con, "SPY", [_msg(d * 1000 + i, "Bearish") for d in range(3) for i in range(120)][:120],
                "2026-12-14")
    for d, day in enumerate(("2026-12-15", "2026-12-16")):
        rs.store_st(con, "SPY", [_msg(5000 + d * 1000 + i, "Bearish") for i in range(120)], day)
    rows = rs.summarize(con, WEEK)["stances"]
    assert rows and all("fade" not in r for r in rows)


def test_export_writes_whole_tables_as_csv_with_no_tmp_left(con, tmp_path):
    import csv
    rs.store_ape(con, "2026-12-15", "wallstreetbets", [_ape("NVDA", 40, name="NVIDIA &amp; Co")],
                 "2026-12-15T23:50:00+00:00")
    rs.store_st(con, "SPY", [_msg(1, "Bullish"), _msg(2)], fetched_day="2026-12-15")
    counts = rs.export(con, tmp_path / "store")
    assert counts == {"ape.csv": 1, "stocktwits.csv": 2}
    ape = list(csv.DictReader((tmp_path / "store" / "ape.csv").open(encoding="utf-8")))
    assert ape[0]["ticker"] == "NVDA" and ape[0]["name"] == "NVIDIA & Co"
    st = list(csv.DictReader((tmp_path / "store" / "stocktwits.csv").open(encoding="utf-8")))
    assert [r["sentiment"] for r in st] == ["Bullish", ""]
    assert not list((tmp_path / "store").glob("*.tmp"))
