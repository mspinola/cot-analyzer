"""The BofA survey card: the hand-kept file is well formed, and the figures say what it says."""
import pandas as pd

from components import bofa_card as bc


def test_the_file_has_one_sourced_row_a_month_without_gaps():
    df = pd.read_csv(bc.DATA, parse_dates=["month"])
    assert list(df["month"]) == list(pd.date_range(df["month"].iloc[0], df["month"].iloc[-1], freq="MS"))
    assert df["cash"].between(2, 8).all() and df["equities"].between(-100, 100).all()
    assert df["crowded_pct"].between(1, 100).all() and df["crowded"].str.startswith("Long").any()
    assert df["source"].str.startswith("https://").all()
    assert df[["cash", "equities", "crowded", "crowded_pct"]].notna().all().all()


def test_read_keeps_the_last_months_and_survives_a_missing_file(tmp_path):
    fms = bc.read()
    assert len(fms.frame) <= bc.MONTHS and fms.last == fms.frame.index[-1]
    assert bc.read(tmp_path / "none.csv") is None


def test_the_figures_carry_the_newest_reading():
    fms = bc.read()
    cash, stocks, crowded = bc.figures(fms)
    new = fms.frame.iloc[-1]
    assert cash.data[0].y[-1] == new["cash"] and stocks.data[0].y[-1] == new["equities"]
    assert crowded.data[0].y[0] == f"{fms.last:%b %Y}" and crowded.data[0].x[0] == new["crowded_pct"]
    assert {s.y0 for s in cash.layout.shapes} == {bc.SELL_AT, bc.BUY_AT}


def test_a_tie_names_both_trades(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text("month,published,survey_start,survey_end,cash,equities,crowded,crowded_pct,source\n"
                 "2026-03,,,,4.3,37,Long gold; Long oil,35,https://x\n")
    assert bc.crowded_figure(bc.read(p)).data[0].customdata[0] == "Long gold / Long oil"
