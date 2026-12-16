"""The consensus snapshot page: what it computes from the stance rows, and what it serves."""
import json

import pytest

import consensus_page as cp

ROWS = [
    {"source": "A", "group": "Newsletters", "asset": "US equities", "stance": -2, "fade": False},
    {"source": "B", "group": "Newsletters", "asset": "US equities", "stance": -1, "fade": False},
    {"source": "C", "group": "Mainstream media", "asset": "US equities", "stance": 1, "fade": False},
    {"source": "D", "group": "YouTube", "asset": "US equities", "stance": 0, "fade": True},
    {"source": "A", "group": "Newsletters", "asset": "Gold", "stance": 1, "fade": False},
    {"source": "C", "group": "Mainstream media", "asset": "Gold", "stance": -1, "fade": False},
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
    assert eq["majority"] == "Bearish" and eq["share"] == 0.5


def test_a_tie_is_a_split_not_a_side():
    assert {a["asset"]: a["majority"] for a in cp.agreement(ROWS)}["Gold"] == "Split"


def test_agreement_is_sorted_from_most_to_least():
    shares = [a["share"] for a in cp.agreement(ROWS)]
    assert shares == sorted(shares, reverse=True)


def test_camp_means_average_within_a_camp():
    _, camps, cells = cp.camp_means(ROWS)
    assert camps == ["Mainstream media", "Newsletters", "YouTube"]
    assert cells[("US equities", "Newsletters")] == (-1.5, 2)


def test_the_scoreboard_tints_written_calls_with_the_camp_scores():
    sb = {"columns": ["Asset", "Consensus call", "Agreement", "Newsletters", "Why"],
          "rows": [["Fed", "Hawkish", "High", "Hawkish", "dots"],
                   ["US stocks", "Split", "Low", "Bearish", "targets"]],
          "row_assets": [None, "US equities"], "camp_groups": {"Newsletters": "Newsletters"}}
    out = cp._scoreboard(sb, ROWS)
    assert "-1.5 · 2 src" in out          # A and B, the two newsletters on US equities
    assert "50% of 4" in out              # the agreement share under the written level
    assert ">Gold<" in out                # scored but not written up: a row of its own


def test_the_us_stocks_chart_lists_every_source_by_camp():
    rows = cp.source_stances(ROWS, "US equities")
    assert [r[1] for r in rows] == ["C", "B", "A", "D"]


def test_text_from_the_file_is_escaped():
    out = cp.render(_doc())
    assert "split &lt;and&gt; hedged" in out
    assert "<and>" not in out


def test_a_camp_can_link_out():
    out = cp.render(_doc(camps=[{"name": "Retail", "bullets": ["x"],
                                 "link": {"label": "Surveys", "url": "https://surveys.bluemagicai.com/"}}]))
    assert 'href="https://surveys.bluemagicai.com/"' in out


def test_the_page_wears_the_monitors_header_with_itself_current():
    out = cp.render(_doc())
    assert 'aria-label="Monitors"' in out
    assert 'href="https://consensus.bluemagicai.com/" title="' in out
    assert 'aria-current="page">Consensus</a>' in out


def test_the_site_is_index_for_the_newest_week_and_a_file_per_older_one(store, tmp_path):
    assert cp.weeks() == ["2026-12-16", "2026-12-09"]
    files = cp.write_site(tmp_path / "out")
    assert list(files) == ["index.html", "week-2026-12-09.html"]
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
