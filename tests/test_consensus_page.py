"""The consensus snapshot page: what it computes from the stance rows, and what it serves."""
import json

import pytest

import consensus_page as cp

ROWS = [
    {"source": "A", "group": "Newsletters", "asset": "US equities", "stance": -2},
    {"source": "B", "group": "Newsletters", "asset": "US equities", "stance": -1},
    {"source": "C", "group": "Mainstream media", "asset": "US equities", "stance": 1},
    {"source": "D", "group": "YouTube", "asset": "US equities", "stance": 0},
    {"source": "A", "group": "Newsletters", "asset": "Gold", "stance": 1},
    {"source": "C", "group": "Mainstream media", "asset": "Gold", "stance": -1},
]


def _doc(week="2026-12-16", **kw):
    doc = {"schema": 1, "week": week, "period": "Dec 9–16, 2026",
           "bottom_line": "The crowd is split <and> hedged.", "stances": ROWS}
    doc.update(kw)
    return doc


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("CONSENSUS_DIR", str(tmp_path))
    for week in ("2026-12-09", "2026-12-16"):
        (tmp_path / f"{week}.json").write_text(json.dumps(_doc(week)), encoding="utf-8")
    (tmp_path / "notes.json").write_text("{}")  # not a week: ignored
    return tmp_path


def test_agreement_counts_each_side_and_names_the_majority():
    by = {a["asset"]: a for a in cp.agreement(ROWS)}
    eq = by["US equities"]
    assert (eq["n"], eq["bull"], eq["neutral"], eq["bear"]) == (4, 1, 1, 2)
    assert eq["share"] == 0.5
    assert eq["majority"] == "Split"      # half is under the 55% line, so no side is named
    assert eq["thin"]                     # four sources


def _rows(asset, *stances, group="Newsletters"):
    return [{"source": f"{asset}{i}", "group": group, "asset": asset, "stance": s}
            for i, s in enumerate(stances)]


def test_a_clear_majority_is_named_and_thin_assets_go_last():
    rows = _rows("Stocks", -1, -1, -2, -1, 0, 1) + _rows("Credit", -2, -2)
    out = cp.agreement(rows)
    assert [(a["asset"], a["majority"], a["thin"]) for a in out] == [
        ("Stocks", "Bearish", False), ("Credit", "Bearish", True)]
    chart = cp._agreement_table(rows)
    assert 'class="thin"' in chart and "few sources" in chart


def test_a_camp_cell_shows_its_score_and_count_without_a_tint():
    sb = {"columns": ["Asset", "Newsletters"], "rows": [["Stocks", "Bearish"], ["Credit", "Bearish"]],
          "row_assets": ["Stocks", "Credit"], "camp_groups": {"Newsletters": "Newsletters"}}
    out = cp._agreement_table(_rows("Stocks", -1, -1, -2) + _rows("Credit", -2, -2), sb)
    assert "background:" not in out and "-2.0 · 2 src" in out and "-1.3 · 3 src" in out


def test_a_neutral_score_prints_zero_not_plus_zero():
    out = cp._diverging_chart(_rows("Stocks", 0, 1), "Stocks")
    assert ">0</span>" in out and "+0" not in out and "+1" in out


def test_the_beside_tiles_sit_next_to_the_computed_media_read():
    rows = _rows("US equities", -1, -1, -2, -1, 0, 1)
    out = cp.render(_doc(stances=rows, beside={"tiles": [
        {"name": "Wall Street targets", "read": "Bullish", "note": "8,590 <avg>"}]}))
    assert "Media and commentary on US equities" in out
    assert "4 bearish of 6 scored voices" in out
    assert 'class="tr pos">Bullish' in out and "8,590 &lt;avg&gt;" in out


def test_the_beside_card_comes_after_the_agreement_table_not_under_the_bottom_line():
    out = cp.render(_doc(
        stances=_rows("US equities", -1, -1, -2, -1, 0, 1),
        drivers={"table": {"columns": ["Driver"], "rows": [["x"]]}},
        beside={"tiles": [{"name": "AAII", "read": "Average", "note": "n"}]}))
    assert (out.index("Bottom line") < out.index("driving the story")
            < out.index("How much the herd agrees")
            < out.index("Commentary vs surveys and Wall Street"))


def test_every_score_is_listed_by_source_with_its_link():
    out = cp.render(_doc(source_links={"A": "https://a.example/"}, details=[
        {"title": "T", "columns": ["x"], "rows": [["1"]]}]))
    assert "Every score, by source" in out
    assert '<a href="https://a.example/" rel="noopener">A</a>' in out
    assert "US equities -2" in out and "Gold +1" in out


def test_table_cells_carry_their_column_name_for_the_phone_layout():
    out = cp._table({"columns": ["Asset", "Why"], "rows": [["Gold", "Fed"]]})
    assert 'data-l="Why">Fed<' in out


def test_a_tie_is_a_split_not_a_side():
    assert {a["asset"]: a["majority"] for a in cp.agreement(ROWS)}["Gold"] == "Split"


def test_agreement_is_sorted_from_most_to_least():
    shares = [a["share"] for a in cp.agreement(ROWS)]
    assert shares == sorted(shares, reverse=True)   # both thin, so by share


def test_camp_means_average_within_a_camp():
    _, camps, cells = cp.camp_means(ROWS)
    assert camps == ["Mainstream media", "Newsletters", "YouTube"]
    assert cells[("US equities", "Newsletters")] == (-1.5, 2)


def test_the_agreement_table_carries_the_camp_calls_and_the_fed_line():
    sb = {"columns": ["Asset", "Consensus call", "Agreement", "Newsletters", "Why"],
          "rows": [["Fed", "Hawkish", "High", "Hawkish", "dots"],
                   ["US stocks", "Split", "Low", "Bearish", "targets"]],
          "row_assets": [None, "US equities"], "camp_groups": {"Newsletters": "Newsletters"}}
    out = cp._agreement_table(ROWS, sb)
    assert "Bearish<small>-1.5 · 2 src" in out   # the written call over A and B's mean
    assert ">Gold<" in out                # scored but not written up: a row of its own
    assert '<p class="fedline"><b>Fed:</b> Hawkish. dots</p>' in out   # not a table row
    assert "Consensus call" not in out and "targets" not in out


def test_the_page_has_no_separate_scoreboard_section():
    out = cp.render(_doc(stances=ROWS, scoreboard={
        "columns": ["Asset", "Newsletters"], "rows": [["US stocks", "Bearish"]],
        "row_assets": ["US equities"], "camp_groups": {"Newsletters": "Newsletters"}}))
    assert 'id="scoreboard"' not in out and "#scoreboard" not in out
    assert 'id="agreement"' in out and "-1.5 · 2 src" in out


def test_the_us_stocks_chart_lists_every_source_by_camp():
    rows = cp.source_stances(ROWS, "US equities")
    assert [r[1] for r in rows] == ["C", "B", "A", "D"]


def test_text_from_the_file_is_escaped():
    out = cp.render(_doc())
    assert "split &lt;and&gt; hedged" in out
    assert "<and>" not in out


def test_a_camp_can_link_out():
    out = cp.render(_doc(camps=[{"name": "Retail", "bullets": ["x"],
                                 "link": {"label": "Surveys", "url": "https://sentiment.bluemagicai.com/"}}]))
    assert 'href="https://sentiment.bluemagicai.com/"' in out


def test_the_page_wears_the_monitors_header_with_itself_current():
    out = cp.render(_doc())
    assert 'aria-label="Monitors"' in out
    assert 'href="https://consensus.bluemagicai.com/" title="' in out
    chip = '<span class="new">New</span>' if cp.ss.is_new("Consensus") else ""
    assert f'aria-current="page">Consensus{chip}</a>' in out


def test_the_site_is_index_for_the_newest_week_and_a_file_per_older_one(store, tmp_path):
    assert cp.weeks() == ["2026-12-16", "2026-12-09"]
    files = cp.write_site(tmp_path / "out")
    assert list(files) == ["index.html", "week-2026-12-09.html", "week-2026-12-16.html",
                          "timeline.html"]
    # The newest week is also under its dated name, for links in the weekly email.
    assert (files["week-2026-12-16.html"].read_text(encoding="utf-8")
            == files["index.html"].read_text(encoding="utf-8"))
    assert 'href="timeline.html">The year in stories' in files["index.html"].read_text(
        encoding="utf-8")
    assert '<a href="./">' in files["timeline.html"].read_text(encoding="utf-8")
    newest = files["index.html"].read_text(encoding="utf-8")
    assert '<option value="./" selected>Week 51 – Dec 16, 2026</option>' in newest
    assert '<option value="week-2026-12-09.html">Week 50 – Dec 9, 2026</option>' in newest
    older = files["week-2026-12-09.html"].read_text(encoding="utf-8")
    assert '<option value="week-2026-12-09.html" selected>' in older
    assert '<noscript><p><a href="./">' in older  # reachable without script


def test_the_week_number_is_the_iso_week():
    assert cp.week_label("2026-12-16") == "Week 51 – Dec 16, 2026"
    assert cp.week_label("2027-01-01") == "Week 53 – Jan 1, 2027"  # ISO: still 2026's week 53


def test_no_weeks_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("CONSENSUS_DIR", str(tmp_path / "missing"))
    assert cp.weeks() == [] and cp.write_site(tmp_path / "out") == {}


def test_a_malformed_week_does_not_load(store):
    assert cp.load("2026-01-01") is None
    assert cp.load("../etc/passwd") is None


def test_the_committed_weeks_render():
    """Every file in consensus/ must load and render: a bad commit there breaks the
    publish, and nothing else checks it."""
    weeks = cp.weeks()
    assert weeks, "consensus/ holds no weeks"
    for week in weeks:
        doc = cp.load(week)
        assert doc["schema"] == cp.SCHEMA and doc["week"] == week
        assert "<table" in cp.render(doc, weeks)


def test_the_export_script_refuses_to_write_nothing(tmp_path, monkeypatch, capsys):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "export_consensus_page",
        Path(__file__).resolve().parent.parent / "scripts" / "export_consensus_page.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("CONSENSUS_DIR", str(tmp_path / "missing"))
    assert mod.main([str(tmp_path / "out")]) == 1
    assert not (tmp_path / "out").exists()


def test_a_cell_that_is_both_bullish_and_bearish_gets_no_single_colour():
    assert cp._tone("🔴 Cautious on the S&P; 🟢 bullish banks") == ""
    assert cp._tone("🟢 Bullish") == "pos" and cp._tone("🔴 Bearish") == "neg"


def test_a_zero_camp_average_is_not_signed():
    rows = [{"source": s, "group": "Mainstream media", "asset": "Gold", "stance": v}
            for s, v in (("A", 1), ("B", -1), ("C", 0))]
    out = cp.render(_doc(stances=rows, scoreboard={
        "columns": ["Asset", "Consensus call", "Agreement", "Mainstream"],
        "rows": [["Gold", "Neutral", "Low", "Neutral"]],
        "row_assets": ["Gold"], "camp_groups": {"Mainstream": "Mainstream media"}}))
    assert "0.0 · 3 src" in out and "+0.0" not in out and "-0.0" not in out


def test_an_asset_with_no_majority_says_which_way_it_leans():
    assert cp._split_label(4, 2, 2) == "Split, leans bullish"
    assert cp._split_label(5, 2, 6) == "Split, leans bearish"
    assert cp._split_label(2, 3, 1) == "Mostly neutral"
    assert cp._split_label(3, 0, 3) == "Split"
    oil = _rows("Oil", 1, 1, 0, 0, 0, -1)
    assert {a["asset"]: a["label"] for a in cp.agreement(oil)}["Oil"] == "Mostly neutral"


def test_the_bottom_line_is_text_only_and_the_trader_points_to_agreement():
    doc = _doc(stances=_rows("US equities", -1, -1, -2, -1, 0, 1))
    doc["herd_trader"] = {"summary": "s", "table": {"columns": ["Position"], "rows": [["x"]]}}
    out = cp.render(doc)
    assert 'class="chips"' not in out
    assert '<a href="#agreement">Agreement</a>' in out


def test_a_headline_only_score_is_marked_but_still_counted():
    rows = _rows("US equities", -1, -1, -2, -1, 0, 0)
    rows[4]["basis"] = "headlines"          # one of the two zeros rests on headlines
    plain = cp.agreement(_rows("US equities", -1, -1, -2, -1, 0, 0))
    assert cp.agreement(rows) == plain      # the flag never changes the count
    assert [r[3] for r in cp.source_stances(rows, "US equities")].count(True) == 1
    out = cp.render(_doc(stances=rows))
    assert 'class="neu dot hollow"' in out and out.count('class="neu dot"') == 1
    assert "1 of these scores rest on headlines" in out
    assert 'US equities4</span><em class="hl"' in out
    clean = cp.render(_doc(stances=plain_rows()))
    assert 'dot hollow"' not in clean and "rest on headlines" not in clean


def plain_rows():
    return _rows("US equities", -1, -1, -2, -1, 0, 0)


def test_the_landing_comes_first_then_the_detail_in_the_bar_order():
    doc = _doc(
        stances=_rows("US equities", -1, -1, -2, -1, 0, 1),
        drivers={"table": {"columns": ["Driver"], "rows": [["x"]]}},
        herd_trader={"table": {"columns": ["Position"], "rows": [["x"]]}},
        fades={"table": {"columns": ["Source"], "rows": [["x"]]}},
        camps=[{"name": "Newsletters", "bullets": ["x"]}],
        beside={"tiles": [{"name": "AAII", "read": "Average", "note": "n"}]},
        numbers={"columns": ["Number"], "rows": [["x"]]},
        coverage={"columns": ["Camp"], "rows": [["x"]]})
    out = cp.render(doc, ["2026-12-16"])
    body = out[out.index("<body>"):]
    order = ["Bottom line", "driving the story", "If the herd were one trader", "The detail",
             'id="fades"', 'id="agreement"', 'id="camps"', 'id="surveys"', 'id="numbers"',
             'id="coverage"']
    spots = [body.index(x) for x in order]
    assert spots == sorted(spots)
    # the bar links only the sections this week has, in the same order, then the year page
    bar = body[body.index('<nav class="jump"'):body.index("</nav>", body.index('<nav class="jump"'))]
    assert [h for h in __import__("re").findall(r'href="([^"]+)"', bar)] == [
        "#fades", "#agreement", "#camps", "#surveys", "#numbers", "#coverage",
        "timeline.html"]
    assert bar.index("</a>") < body.index("Bottom line")


def test_the_bottom_sections_start_folded_and_the_rest_do_not():
    table = {"columns": ["Camp"], "rows": [["x"]]}
    out = cp.render(_doc(details=[{"title": "More", **table}], coverage=table, numbers=table,
                         beside={"tiles": [{"name": "n", "read": "r"}]},
                         catalysts=["x"]))
    for sid in ("surveys", "details", "coverage"):
        assert f'<section id="{sid}" class="card "><details class="sect"><summary><h2>' in out
    for title in ("Key numbers", "Catalysts ahead"):
        assert f'<details class="sect"><summary><h2>{title}</h2></summary>' in out
    assert out.count('<details class="sect">') == 5
    assert cp.OPEN_SCRIPT in out  # a jump-bar link opens the section it lands on


def test_camp_calls_get_muted_dots_not_emoji_and_neutral_is_grey():
    sb = {"columns": ["Asset", "Newsletters", "YouTube"],
          "rows": [["Stocks", "🟡 Neutral", "🔴 Bearish"]], "row_assets": ["Stocks"],
          "camp_groups": {"Newsletters": "Newsletters", "YouTube": "YouTube"}}
    out = cp._agreement_table(_rows("Stocks", 0, 0, 0), sb)
    assert '<span class="nt"><i class="nd neu"></i> Neutral</span>' in out
    assert '<i class="nd neg"></i> Bearish' in out and "🟡" not in out and "🔴" not in out


def test_every_camp_call_reads_the_same_way():
    assert cp._camp_call("No read") == ('<span class="nt">No read</span>', "")
    assert cp._camp_call("Bearish (Nathan only)") == ('<i class="nd neg"></i> Bearish', "Nathan only")
    assert cp._camp_call("Bearish (1 voice)") == ('<i class="nd neg"></i> Bearish', "")
    assert cp._camp_call("⚖️ Split") == ('<i class="nd neu"></i> Split', "")
    assert cp._camp_call("🟢 Lean bullish")[0] == '<i class="nd pos"></i> Lean bullish'


def test_the_reading_notes_are_folded_and_other_tables_get_muted_dots():
    out = cp.render(_doc(stances=_rows("US equities", -1, -1, -2, -1, 0, 1),
                         agreement_note="Read with care.",
                         drivers={"table": {"columns": ["#", "Driver", "What happened",
                                                        "Who it moves", "Reaction"],
                                            "rows": [["1", "Fed", "Hiked", "All", "🔴 Selling"]]}}))
    assert "<summary>How to read this</summary>" in out and "<li>Read with care.</li>" in out
    assert '<i class="nd neg"></i> Selling' in out and "🔴" not in out


MIDWEEK = {"schema": 1, "date": "2026-12-23", "since": "2026-12-20", "period": "Dec 21–23",
           "summary": "Gold cracked.", "read": 18, "of": 44, "holding": "Stocks held.",
           "changes": [{"asset": "Gold", "was": "🟢 Bullish", "now": "Split", "why": "Two turned"}]}


def test_the_midweek_card_sits_under_the_bottom_line_and_says_it_is_partial():
    out = cp.render(_doc(stances=ROWS), midweek=MIDWEEK)
    assert out.index("Bottom line") < out.index('id="midweek"') < out.index("The detail")
    assert "Midweek check · Wed Dec 23" in out and "1 call moved" in out
    assert "from 18 of 44 voices" in out and "still Sunday" in out
    quiet = cp.render(_doc(stances=ROWS), midweek=dict(MIDWEEK, changes=[]))
    assert "No call has flipped since Sunday." in quiet and "no change" in quiet
    assert 'id="midweek"' not in cp.render(_doc(stances=ROWS))


def test_a_midweek_file_is_found_by_its_sunday_and_is_never_a_week(tmp_path, monkeypatch):
    (tmp_path / "midweek").mkdir()
    (tmp_path / "midweek" / "2026-12-23.json").write_text(json.dumps(MIDWEEK), encoding="utf-8")
    (tmp_path / "2026-12-20.json").write_text(
        json.dumps(_doc(week="2026-12-20", stances=ROWS)), encoding="utf-8")
    monkeypatch.setenv("CONSENSUS_DIR", str(tmp_path))
    assert cp.weeks() == ["2026-12-20"]
    assert cp.midweek_for("2026-12-20")["date"] == "2026-12-23"
    assert cp.midweek_for("2026-12-13") is None
    written = cp.write_site(tmp_path / "site")
    assert 'id="midweek"' in written["index.html"].read_text(encoding="utf-8")
    assert not any("midweek" in name for name in written)


def test_a_beside_tile_can_link_out():
    out = cp.render(_doc(stances=ROWS, beside={"tiles": [
        {"name": "Investor surveys", "read": "Neutral", "note": "About average.",
         "link": {"label": "Surveys monitor", "url": "https://sentiment.bluemagicai.com/"}}]}))
    assert '<p class="more"><a href="https://sentiment.bluemagicai.com/">Surveys monitor &rarr;</a></p>' in out


def test_herd_conviction_is_filled_from_the_scores_by_the_agreement_cutoffs():
    def rows(asset, *vals):
        return [{"source": f"{asset}{i}", "group": "Newsletters", "asset": asset, "stance": v}
                for i, v in enumerate(vals)]
    stances = (rows("Gold", 1, 1, 2, 1, -1) + rows("US equities", -1, -1, -1, 0, 1, 1)
               + rows("AI / semis", -1, -2, -1, 0, 1, 0, -1) + rows("Oil", 1, 1))
    table = {"columns": ["Position", "Size", "Conviction", "Why"],
             "rows": [["🟢 Long gold", "Small", "Low", "w"], ["🔴 US equities", "Under", "High", "w"],
                      ["🔴 Underweight AI / semis", "Under", "x", "w"], ["🟢 Long oil", "Small", "High", "w"],
                      ["🟡 Cash", "Big", "High", "w"]]}
    filled, n = cp.herd_conviction(table, stances)
    assert [r[2] for r in filled["rows"]] == ["High", "Low", "Medium", "Thin", "High"] and n == 4
    assert table["rows"][0][2] == "Low"                       # the week's file is not changed
    doc = {"week": "2026-12-20", "bottom_line": "b", "stances": stances,
           "herd_trader": {"summary": "s", "table": table}}
    out = cp.render(doc, ["2026-12-20"])
    assert "Conviction is the herd" in out and "70% or more" in out


def test_export_pdf_button_and_print_rules_keep_the_dots():
    out = cp.render(_doc(stances=_rows("US equities", -1, -1, -2, -1, 0, 1)), ["2026-12-16"])
    assert 'id="export-pdf"' in out and "window.print()" in out
    assert 'data-week="2026-12-16"' in out
    # browsers drop background colours in print unless told not to: the dots are backgrounds
    css = out[out.index("@media print"):]
    assert "print-color-adjust: exact" in css
    assert "nav.jump" in css and "button.pdf" in css
    # a page with no history still gets the button
    assert 'id="export-pdf"' in cp.render(_doc(stances=_rows("US equities", 1, 1, 1, 1, 0, 0)))


def _ags(**kw):
    a = {"usda": {"date": "2026-12-10", "next": "2027-01-12"},
         "funds_date": "2026-12-16", "funds_prev": "2026-12-08",
         "crops": [{"crop": "Corn", "usda": "Stocks <up>.",
                    "analysts": [{"name": "Karen Braun", "lean": "bullish", "view": "Sees upside."}],
                    "funds": {"net": -203136, "change": -75895, "low": -353983, "high": 431062}}]}
    a.update(kw)
    return a


def test_ags_sits_before_the_surveys_and_says_it_is_not_scored():
    out = cp.render(_doc(ags=_ags(), beside={"tiles": [{"name": "n", "read": "r"}]},
                         numbers={"columns": ["Number"], "rows": [["x"]]}))
    assert out.index('id="ags"') < out.index('id="surveys"') < out.index('id="numbers"')
    assert '<a href="#ags">Ags</a>' in out
    assert "Not part of the consensus score" in out and "due Jan 12" in out
    assert "Stocks &lt;up&gt;." in out
    assert 'id="ags"' not in cp.render(_doc())     # a week without it draws nothing


def test_the_analysts_cell_counts_the_leans_and_names_the_show():
    who = {"name": "Karen Braun", "lean": "bullish", "view": "Up <soon>."}
    guest = {"name": "A Guest", "show": "Commodity Week", "lean": "bearish", "view": "Lower."}
    out = cp._analysts_cell([who, guest, dict(guest, name="B")])
    assert out.startswith("<details><summary>1 bullish, 2 bearish</summary>")   # folded
    assert "<b>A Guest</b> (Commodity Week): Lower." in out
    assert 'aria-label="bearish"' in out and "Up &lt;soon&gt;." in out
    assert "No views this week" in cp._analysts_cell([])


@pytest.mark.parametrize("net, change, head, moved", [
    (-203136, -75895, "Net short 203,000", "76,000 more short than Dec 8"),
    (-50000, 20000, "Net short 50,000", "20,000 less short than Dec 8"),
    (112920, -4441, "Net long 113,000", "4,000 less long than Dec 8"),
    (10000, 30000, "Net long 10,000", "was net short 20,000 on Dec 8"),
    (10000, 100, "Net long 10,000", "little changed since Dec 8"),
])
def test_the_fund_cell_words_come_from_the_numbers(net, change, head, moved):
    out = cp._funds_cell({"net": net, "change": change, "low": -300000, "high": 300000}, "Dec 8")
    assert f"<b>{head}</b>" in out and moved in out


def test_the_fund_marker_sits_between_the_three_year_low_and_high():
    f = {"net": -100, "change": 0, "low": -100, "high": 300}
    assert 'left:0%' in cp._funds_cell(f, "Dec 8")
    assert 'left:100%' in cp._funds_cell(dict(f, net=300), "Dec 8")
    assert 'left:50%' in cp._funds_cell(dict(f, net=100), "Dec 8")


def test_source_chart_is_two_balanced_columns_of_whole_camps():
    rows = (_rows("Stocks", *[1] * 9, group="Mainstream media") + _rows("Stocks", *[0] * 11)
            + _rows("Stocks", *[-1] * 9, group="YouTube")
            + _rows("Stocks", *[1] * 4, group="TV and podcasts"))
    left, right = cp._diverging_chart(rows, "Stocks").split('<div class="dc">')[1:]
    assert [left.count('class="dg"'), right.count('class="dg"')] == [2, 2]
    assert "Newsletters" in left and "YouTube" in right      # in the page's camp order
    assert left.count("−2 bearish") == right.count("−2 bearish") == 1


def test_source_chart_with_one_camp_is_a_single_column():
    out = cp._diverging_chart(_rows("Stocks", 1, 0, -1), "Stocks")
    assert out.count('class="dc"') == 1
