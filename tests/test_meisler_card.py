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


def test_the_weeks_read_off_her_chart_are_joined_ahead_and_marked(tmp_path):
    old = pd.read_csv(mc.CHART, parse_dates=["date"])
    typed = mc.read(mc.DATA)
    assert (old["date"].dt.dayofweek == 5).all() and old["date"].is_unique
    assert old["date"].max() < typed.frame.index[0] and old["votes"].isna().all()
    assert ((old["up"] + old["down"] - 100).abs() < 0.01).all()
    assert not typed.frame["estimated"].any() and mc.typed_from(typed) is None
    poll = mc.read()
    est = poll.frame["estimated"]
    assert est.sum() == len(old) and len(poll.frame) == len(old) + (~est).sum()
    assert poll.frame.index.is_monotonic_increasing and est[: len(old)].all()
    assert mc.typed_from(poll) == poll.frame.index[len(old)]
    # A chart week the typed file already has is the typed file's.
    late = tmp_path / "late.csv"
    late.write_text("date,up,down,votes,source\n2024-11-30,10,90,,x\n2024-12-07,10,90,,x\n")
    joined = mc.read(mc.DATA, chart=late).frame
    assert joined["estimated"].sum() == 1 and joined.loc["2024-12-07", "up"] == typed.frame["up"].iloc[0]
    price, after = mc.figures(poll, _spy(poll))[2:4]
    assert any(a.text == "read off her chart" for a in price.layout.annotations)
    assert price.data[0].customdata[0][1] and not price.data[0].customdata[-1][1]
    assert any(f"{len(old)} read off her chart" in a.text for a in after.layout.annotations)


def test_rank_counts_polls_at_or_below_the_newest(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("date,up,down,votes,source\n2026-01-03,60,40,10,https://x\n"
                 "2026-01-10,40,60,10,https://x\n2026-01-17,55,45,10,https://x\n")
    poll = mc.read(p)
    assert mc.rank(poll) == (2, 3)
    assert "2nd highest of 3" in mc.price_figure(poll).layout.annotations[0].text


def _spy(poll):
    """A weekly SPY keyed by Friday that rises 1% a week, from before the first poll."""
    fridays = pd.date_range(poll.frame.index[0] - pd.Timedelta(days=8),
                            poll.frame.index[-1], freq="W-FRI")
    return pd.Series([100 * 1.01 ** i for i in range(len(fridays))], index=fridays)


def test_forward_returns_start_from_the_friday_before_each_poll():
    poll = mc.read(mc.DATA)
    fwd = mc.forward(poll, _spy(poll))
    first = fwd.iloc[0]
    assert round(first["w1"], 6) == 1.0 and round(first["w4"], 6) == round((1.01 ** 4 - 1) * 100, 6)
    # The newest poll's weeks have not happened.
    assert fwd.iloc[-1].isna().all()
    assert mc.forward(poll, None) is None


def test_outcomes_group_by_the_up_share(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("date,up,down,votes,source\n2026-01-03,70,30,10,https://x\n"
                 "2026-01-10,30,70,10,https://x\n2026-01-17,55,45,10,https://x\n"
                 "2026-01-24,50,50,10,https://x\n2026-01-31,50,50,10,https://x\n"
                 "2026-02-07,50,50,10,https://x\n")
    poll = mc.read(p)
    rows = {label: (n, cells) for label, n, cells in mc.outcomes(poll, _spy(poll))}
    assert rows["Every poll"][0] == 6 and rows["Up ≥ 65%"][0] == 1
    assert rows["Up ≤ 35%"][0] == 1 and rows["Up ≤ 40%"][0] == 1
    mean, share_up, n = rows["Up ≥ 65%"][1][1]
    assert round(mean, 6) == 1.0 and share_up == 100 and n == 1


def test_the_figures_carry_the_newest_poll():
    poll = mc.read()
    spy = _spy(poll)
    recent, latest, price, after = mc.figures(poll, spy)[:4]
    new = poll.frame.iloc[-1]
    assert len(recent.data[0].y) == min(mc.RECENT_WEEKS, len(poll.frame))
    assert recent.data[0].y[-1] == new["net"] and recent.data[0].text[-1] == f"{new['net']:+.0f}"
    texts = [a.text for a in latest.layout.annotations]
    assert f"{new['up']:.1f}%" in texts and f"{new['down']:.1f}%" in texts
    assert any(f"{int(new['votes']):,} votes" in t for t in texts)
    # The wide-spread lines sit where Meisler puts them.
    dashed = {s.y0 for s in recent.layout.shapes if s.line.dash == "dot"}
    assert dashed == {mc.WIDE, -mc.WIDE}
    # Poll bars and the SPY line, on two axes.
    assert len(price.data) == 2 and price.data[1].yaxis == "y2"
    assert price.data[0].y[-1] + 50 == new["up"]
    cells = [a.text for a in after.layout.annotations]
    assert any(t.startswith("Every poll") for t in cells) and any("% up" in t for t in cells)
    # Without SPY the poll still draws, and the table says why it is empty.
    _, _, alone, empty = mc.figures(poll)[:4]
    assert len(alone.data) == 1
    assert any("No SPY" in a.text for a in empty.layout.annotations)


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
    assert poll.last == pd.Timestamp("2026-12-26") and (~poll.frame["estimated"]).sum() == len(mc.read(mc.DATA).frame) + 1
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


def _scored(tmp_path, closes, rows):
    """A poll file of `rows` ((Saturday, up), ...) read against daily `closes` from
    Friday 2026-01-02."""
    p = tmp_path / "s.csv"
    p.write_text("date,up,down,votes,source\n" + "".join(
        f"{d},{u},{100 - u},10,https://x\n" for d, u in rows))
    index = pd.Series(closes, index=pd.bdate_range("2026-01-02", periods=len(closes)), dtype=float)
    return mc.read(p, index=index)


def test_calls_ask_which_100_points_the_index_closed_beyond_first(tmp_path):
    # Friday 5000; then 5050, 5099.9 (not yet), 5100 (up, 3rd session); the next Friday
    # 5120 falls 100 in one session; the last poll has nothing 100 away after it.
    closes = [5000, 5050, 5099.9, 5100, 5110, 5120, 5020, 5030, 5040, 5050, 5060]
    poll = _scored(tmp_path, closes, [("2026-01-03", 60), ("2026-01-10", 70),
                                      ("2026-01-17", 50)])
    got = mc.calls(poll)
    assert got["base"].tolist() == [5000, 5120, 5060]
    assert got["first"].tolist() == ["up", "down", None]
    assert got["days"].tolist()[:2] == [3, 1]
    assert got["right"].tolist() == [True, False, None]
    rows, up_first = mc.hit_rates(poll)
    assert rows[0] == ("Every decided poll", 1, 2) and up_first == 50
    assert ("Majority said Up", 1, 2) in rows and all(r[0] != "Majority said Down" for r in rows)
    assert mc.blocks(poll) == mc.BLOCKS + mc.SCORED_BLOCKS and len(mc.figures(poll)) == 6
    right, marked = mc.figures(poll)[4:]
    assert list(right.data[0].x[:1]) == [50] and len(marked.data[1].x) == 3


def test_a_tie_a_close_chart_read_and_a_missing_index_get_no_verdict(tmp_path):
    closes = [5000, 5100, 5200, 5300]
    tie = _scored(tmp_path, closes, [("2026-01-03", 50)])
    assert mc.calls(tie)["right"].tolist() == [None] and mc.hit_rates(tie) is None
    assert mc.blocks(tie) == mc.BLOCKS and len(mc.figures(tie)) == 4
    # A chart-read week 0.8 from even has a result but no side; 1.2 from even has both.
    chart = tmp_path / "c.csv"
    chart.write_text("date,up,down,votes,source\n2026-01-03,50.4,49.6,,x\n2026-01-10,50.6,49.4,,x\n")
    typed = tmp_path / "t.csv"
    typed.write_text("date,up,down,votes,source\n2026-01-17,60,40,10,https://x\n")
    index = pd.Series([5000.0, 5100, 5200, 5300, 5400, 5500, 5600, 5700, 5800, 5900, 6000, 6100],
                      index=pd.bdate_range("2026-01-02", periods=12))
    got = mc.calls(mc.read(typed, chart=chart, index=index))
    assert got["first"].tolist() == ["up", "up", "up"] and got["right"].tolist() == [None, True, True]
    bare = mc.read(typed)
    assert bare.index is None and mc.calls(bare) is None and mc.blocks(bare) == mc.BLOCKS
