"""The Schwab STAX card: the hand-kept file is well formed, and the figures say what it says."""
import pandas as pd

from components import stax_card as sc


def test_the_file_has_one_sourced_row_a_month_without_gaps():
    df = pd.read_csv(sc.DATA, parse_dates=["month", "published"])
    assert list(df["month"]) == list(pd.date_range(df["month"].iloc[0], df["month"].iloc[-1], freq="MS"))
    assert df["score"].between(30, 90).all()
    assert df["source"].str.startswith("https://").all()
    dated = df.dropna(subset=["published"])
    assert (dated["published"] > dated["month"] + pd.offsets.MonthEnd(0)).all()


def test_the_name_lists_are_five_and_five_or_both_blank():
    df = pd.read_csv(sc.DATA)
    for bought, sold in zip(df["bought"], df["sold"]):
        assert pd.isna(bought) == pd.isna(sold)
        if not pd.isna(bought):
            assert len(bought.split()) == len(sold.split()) == 5
            assert not set(bought.split()) & set(sold.split())


def test_read_keeps_the_last_months_and_survives_a_missing_file(tmp_path):
    stax = sc.read()
    assert len(stax.frame) <= sc.MONTHS and stax.last == stax.frame.index[-1]
    assert sc.read(tmp_path / "none.csv") is None


def test_the_figures_carry_the_newest_reading():
    stax = sc.read()
    score, change, _, _ = sc.figures(stax)
    new = stax.frame.iloc[-1]
    assert score.data[0].y[-1] == new["score"] and score.data[0].text[-1] == f"{new['score']:.1f}"
    assert score.layout.xaxis.ticktext[-1] == f"{stax.last:%b}<br>{stax.last:%Y}"
    assert change.data[0].y[-1] == new["score"] - stax.frame["score"].iloc[-2]


def test_the_list_blocks_put_the_newest_release_on_top():
    stax = sc.read()
    new = stax.frame.iloc[-1]
    for column, fig in (("bought", sc.bought_figure(stax)), ("sold", sc.sold_figure(stax))):
        texts = [a.text for a in fig.layout.annotations]
        assert texts[1] == f"{stax.last:%b %y}"
        assert texts[2].startswith("<b>") and all(n in texts[2] for n in new[column].split())
        assert texts[-1].startswith(f"Most months since ")
        assert sum(t[:3] in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                             "Oct", "Nov", "Dec") and len(t) == 6 for t in texts) == sc.LIST_MONTHS


def test_most_often_counts_every_month_newest_first_on_ties(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("month,published,score,bought,sold,source\n"
                 "2026-01,,50,A B C D E,V W X Y Z,https://x\n"
                 "2026-02,,52,A B C D F,V W X Y Q,https://x\n"
                 "2026-03,,51,,,https://x\n")
    stax = sc.read(p)
    assert sc.most_often(stax, "bought") == [("A", 2), ("B", 2), ("C", 2), ("D", 2), ("F", 1)]
    # A month without names is left out of the table, not drawn empty.
    texts = [a.text for a in sc.bought_figure(stax).layout.annotations]
    assert "Mar 26" not in texts and "Feb 26" in texts


def test_the_store_file_wins_over_the_seed(tmp_path, monkeypatch):
    live = tmp_path / sc.STORE_FILE
    assert sc.source_path(tmp_path) == sc.DATA
    live.parent.mkdir(parents=True)
    live.write_text("month,published,score,bought,sold,source\n2026-01,,50,,,https://x\n2026-02,,52,,,https://x\n")
    monkeypatch.setenv("MARKETDATA_STORE", str(tmp_path))
    assert sc.source_path() == live and sc.read().frame["score"].iloc[-1] == 52
