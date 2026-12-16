"""The consensus snapshot page: what it computes from the stance rows, and what it serves."""
import json

import pytest

import consensus_page as cp
import routing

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


def test_the_page_is_script_free_and_wears_the_monitors_header():
    out = cp.render(_doc())
    assert "<script" not in out
    assert 'aria-label="Monitors"' in out


def test_the_newest_week_is_the_default_and_the_dropdown_holds_every_week(store):
    assert cp.weeks() == ["2026-12-16", "2026-12-09"]
    out = cp.page()
    assert '<option value="2026-12-16" selected>Week 2 – Dec 16, 2026</option>' in out
    assert '<option value="2026-12-09">Week 1 – Dec 9, 2026</option>' in out
    assert 'action="/consensus"' in out and 'name="week"' in out
    assert '<option value="2026-12-09" selected>' in cp.page("2026-12-09")


def test_a_missing_or_malformed_week_is_none(store):
    assert cp.page("2026-01-01") is None
    assert cp.page("../etc/passwd") is None


def test_no_files_means_no_page(tmp_path, monkeypatch):
    monkeypatch.setenv("CONSENSUS_DIR", str(tmp_path / "missing"))
    assert cp.weeks() == [] and cp.page() is None


def test_the_guard_admits_the_page_in_date_shape_only():
    assert routing.CONSENSUS_RE.match("/consensus")
    assert routing.CONSENSUS_RE.match("/consensus/2026-12-16")
    assert not routing.CONSENSUS_RE.match("/consensus/anything")


def test_the_committed_weeks_render():
    """Every file in consensus/ must load and render: a bad commit there is a 500 on the
    live page, and nothing else checks it."""
    weeks = cp.weeks()
    assert weeks, "consensus/ holds no weeks"
    for week in weeks:
        doc = cp.load(week)
        assert doc["schema"] == cp.SCHEMA and doc["week"] == week
        assert "<table" in cp.render(doc, weeks)


def test_the_route_serves_the_newest_week_and_404s_a_missing_one(store):
    import app_cot
    client = app_cot.app.server.test_client()
    ok = client.get("/consensus")
    assert ok.status_code == 200 and b"Bottom line" in ok.data
    assert client.get("/consensus/2026-12-09").status_code == 200
    assert client.get("/consensus/2020-01-03").status_code == 404
    picked = client.get("/consensus?week=2026-12-09")
    assert picked.status_code == 302 and picked.headers["Location"].endswith("/consensus/2026-12-09")
    assert client.get("/consensus?week=2026-12-16").headers["Location"].endswith("/consensus")
