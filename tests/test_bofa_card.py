"""The BofA survey card: the history file is well formed, and the figures say what it says."""
import pandas as pd

from components import bofa_card as bc


def test_the_file_has_one_sourced_row_a_month_without_gaps():
    df = pd.read_csv(bc.DATA, parse_dates=["month"])
    assert tuple(df.columns) == bc.COLUMNS
    assert list(df["month"]) == list(pd.date_range(df["month"].iloc[0], df["month"].iloc[-1], freq="MS"))
    assert df["month"].iloc[0] == pd.Timestamp("2019-12-01")
    assert df["cash"].between(2, 8).all() and df["equities"].between(-100, 100).all()
    assert df[["growth", "inflation"]].stack().dropna().between(-100, 100).all()
    assert df["crowded_pct"].between(1, 100).all() and df["crowded"].str.startswith("Long").any()
    assert df["tail_risk_pct"].dropna().between(1, 100).all()
    assert df["tail_risk"].isna().equals(df["tail_risk_pct"].isna())
    assert df["source"].str.startswith("https://").all()
    assert df[["cash", "equities", "crowded", "crowded_pct"]].notna().all().all()


def test_read_keeps_the_last_months_and_survives_a_missing_file(tmp_path):
    fms = bc.read()
    assert len(fms.frame) <= bc.MONTHS and fms.last == fms.frame.index[-1]
    assert bc.read(tmp_path / "none.csv") is None


def test_the_store_file_wins_over_the_seed(tmp_path):
    assert bc.source_path(tmp_path) == bc.DATA
    live = tmp_path / bc.STORE_FILE
    live.parent.mkdir(parents=True)
    live.write_text(bc.DATA.read_text().replace(",3.5,51,", ",3.1,51,"))
    assert bc.source_path(tmp_path) == live
    assert bc.read(store=tmp_path).frame["cash"].iloc[-1] == 3.1


def test_the_figures_carry_the_newest_reading():
    fms = bc.read()
    cash, stocks, crowded, growth, inflation, tail = bc.figures(fms)
    new = fms.frame.iloc[-1]
    assert cash.data[0].y[-1] == new["cash"] and stocks.data[0].y[-1] == new["equities"]
    assert growth.data[0].y[-1] == new["growth"] and inflation.data[0].y[-1] == new["inflation"]
    assert crowded.data[0].y[0] == f"{fms.last:%b %Y}" and crowded.data[0].x[0] == new["crowded_pct"]
    assert tail.data[0].customdata[0] == new["tail_risk"] and tail.data[0].x[0] == new["tail_risk_pct"]
    assert {s.y0 for s in cash.layout.shapes} == {bc.SELL_AT, bc.BUY_AT}


HEADER = ",".join(bc.COLUMNS) + "\n"


def test_a_tie_names_both_trades(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text(HEADER + "2026-03,,,,4.3,37,7,45,Long gold; Long oil,35,A; B,30,https://x\n")
    fms = bc.read(p)
    assert bc.crowded_figure(fms).data[0].customdata[0] == "Long gold / Long oil"
    assert bc.tail_figure(fms).data[0].customdata[0] == "A / B"


def test_a_month_without_a_number_has_no_bar_and_says_so(tmp_path):
    p = tmp_path / "f.csv"
    p.write_text(HEADER + "2025-01,,,,3.9,41,-8,-7,Long Mag 7,53,Inflation,41,https://x\n"
                          "2025-02,,,,3.5,35,,-4,Long Mag 7,56,,,https://x\n")
    fms = bc.read(p)
    growth = bc.growth_figure(fms)
    assert list(growth.data[0].text) == ["-8", ""]
    tail = bc.tail_figure(fms)
    assert any("not reported" in a.text for a in tail.layout.annotations)
