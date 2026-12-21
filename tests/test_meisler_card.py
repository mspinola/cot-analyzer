"""Helene Meisler's Saturday poll card: the hand-kept file is well formed, and the figures
say what it says."""
import pandas as pd

from components import meisler_card as mc


def test_the_file_has_one_sourced_saturday_row_a_poll():
    df = pd.read_csv(mc.DATA, parse_dates=["date"])
    assert (df["date"].dt.dayofweek == 5).all()
    assert df["date"].is_monotonic_increasing and df["date"].is_unique
    # Two answers, as X prints them: they add to 100 up to its rounding.
    assert ((df["up"] + df["down"] - 100).abs() <= 0.2).all()
    assert df["up"].between(0, 100).all() and (df["votes"] > 0).all()
    assert df["source"].str.match(r"https://x\.com/Chartfest1/status/\d+$").all()
    assert df["source"].is_unique


def test_read_adds_the_net_spread_and_survives_a_missing_file(tmp_path):
    poll = mc.read()
    new = poll.frame.iloc[-1]
    assert poll.last == poll.frame.index[-1] and new["net"] == new["up"] - new["down"]
    assert mc.read(tmp_path / "none.csv") is None
    empty = tmp_path / "e.csv"
    empty.write_text("date,up,down,votes,source\n")
    assert mc.read(empty) is None


def test_rank_counts_polls_at_or_below_the_newest(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("date,up,down,votes,source\n2026-01-03,60,40,10,https://x\n"
                 "2026-01-10,40,60,10,https://x\n2026-01-17,55,45,10,https://x\n")
    poll = mc.read(p)
    assert mc.rank(poll) == (2, 3)
    assert "2nd most bullish of 3" in mc.history_figure(poll).layout.annotations[0].text


def test_the_figures_carry_the_newest_poll():
    poll = mc.read()
    recent, history, latest = mc.figures(poll)
    new = poll.frame.iloc[-1]
    assert len(recent.data[0].y) == min(mc.RECENT_WEEKS, len(poll.frame))
    assert recent.data[0].y[-1] == new["net"] and recent.data[0].text[-1] == f"{new['net']:+.0f}"
    assert history.data[0].y[-1] == new["net"] and len(history.data[0].y) == len(poll.frame)
    # The first tick carries its year; the newest, highest and lowest polls their number.
    assert history.layout.xaxis.ticktext[0][-4:].isdigit()
    named = [a.text for a in history.layout.annotations]
    for v in (new["net"], poll.frame["net"].max(), poll.frame["net"].min()):
        assert f"{v:+.0f}" in named
    texts = [a.text for a in latest.layout.annotations]
    assert f"{new['up']:.1f}%" in texts and f"{new['down']:.1f}%" in texts
    assert any(f"{int(new['votes']):,} votes" in t for t in texts)
    # The wide-spread lines sit where Meisler puts them.
    dashed = {s.y0 for s in recent.layout.shapes if s.line.dash == "dot"}
    assert dashed == {mc.WIDE, -mc.WIDE}


# --- the entry script -------------------------------------------------------------------

def _script():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "add_meisler_poll.py"
    spec = importlib.util.spec_from_file_location("add_meisler_poll", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


URL = "https://x.com/Chartfest1/status/2136794200000000000"


def test_the_script_and_the_card_agree_on_the_files():
    am = _script()
    assert am.SEED == mc.DATA and am.STORE_FILE == mc.STORE_FILE and am.COLUMNS == mc.COLUMNS


def test_the_first_entry_seeds_the_store_and_the_card_reads_it(tmp_path):
    import datetime as dt
    am = _script()
    said = am.add(58.4, 1802, URL + "?s=46&t=abc", store=tmp_path, today=dt.date(2026, 12, 28))
    assert said.startswith("seeded") and "added 2026-12-26: Up 58.4, Down 41.6" in said
    poll = mc.read(store=tmp_path)
    assert mc.source_path(tmp_path) == tmp_path / mc.STORE_FILE
    assert poll.last == pd.Timestamp("2026-12-26") and len(poll.frame) == len(mc.read(mc.DATA).frame) + 1
    new = poll.frame.iloc[-1]
    assert (new["up"], new["down"], new["votes"], new["source"]) == (58.4, 41.6, 1802, URL)
    # Again with the same numbers: nothing to do. With others: refused, file unchanged.
    assert "nothing to add" in am.add(58.4, 1802, URL, store=tmp_path, date=dt.date(2026, 12, 26))
    before = (tmp_path / mc.STORE_FILE).read_bytes()
    try:
        am.add(60.0, 1802, URL, store=tmp_path, date=dt.date(2026, 12, 26))
        raise AssertionError("a changed Saturday was accepted")
    except am.Refused as e:
        assert "Fix that row by hand" in str(e)
    assert (tmp_path / mc.STORE_FILE).read_bytes() == before


def test_the_script_refuses_bad_rows_and_writes_nothing(tmp_path):
    import datetime as dt
    am = _script()
    sat = dt.date(2026, 12, 26)
    for kwargs in (dict(date=dt.date(2026, 12, 27)),                 # a Sunday
                   dict(date=sat, down=50.0),                          # does not add to 100
                   dict(date=sat, url="https://x.com/someone/status/1"),
                   dict(date=sat, url=mc.read(mc.DATA).frame["source"].iloc[-1])):  # reused link
        url = kwargs.pop("url", URL)
        try:
            am.add(58.4, 1802, url, store=tmp_path, **kwargs)
            raise AssertionError(f"accepted {kwargs} {url}")
        except am.Refused:
            pass
    stored = tmp_path / mc.STORE_FILE
    assert not stored.exists() or stored.read_bytes() == mc.DATA.read_bytes()
    assert am.main([ "58.4", "1,802", URL, "--store", str(tmp_path), "--date", "2026-12-26"]) == 0
    assert am.main(["58.4", "1802", "not a link", "--store", str(tmp_path)]) == 1


def test_the_latest_saturday():
    import datetime as dt
    am = _script()
    assert am.latest_saturday(dt.date(2026, 12, 21)) == dt.date(2026, 12, 19)
    assert am.latest_saturday(dt.date(2026, 12, 19)) == dt.date(2026, 12, 19)


def test_the_consensus_gather_reads_the_store_file_first(tmp_path):
    import datetime as dt
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import consensus_gather as cg
    assert cg.MEISLER_STORE_FILE == mc.STORE_FILE and cg.MEISLER_SEED == mc.DATA
    seed = mc.read(mc.DATA)
    assert f"Newest {seed.last:%Y-%m-%d}" in cg.meisler_poll(tmp_path)
    _script().add(58.4, 1802, URL, store=tmp_path, date=dt.date(2026, 12, 26))
    text = cg.meisler_poll(tmp_path)
    assert "Newest 2026-12-26: net +16.8" in text
    assert cg.week_saturday(dt.date(2026, 12, 21)) == dt.date(2026, 12, 19)
