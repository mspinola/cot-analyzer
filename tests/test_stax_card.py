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
    score, change, names = sc.figures(stax)
    new = stax.frame.iloc[-1]
    assert score.data[0].y[-1] == new["score"] and score.data[0].text[-1] == f"{new['score']:.1f}"
    assert score.layout.xaxis.ticktext[-1] == f"{stax.last:%b}<br>{stax.last:%Y}"
    assert change.data[0].y[-1] == new["score"] - stax.frame["score"].iloc[-2]
    texts = [a.text for a in names.layout.annotations]
    assert all(n in texts for n in (new["bought"] + " " + new["sold"]).split())


def test_a_release_without_names_says_so(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("month,published,score,bought,sold,source\n2026-01,,50,,,https://x\n2026-02,,52,,,https://x\n")
    texts = [a.text for a in sc.names_figure(sc.read(p)).layout.annotations]
    assert texts.count("none listed") == 2
