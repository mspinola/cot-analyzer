"""The site's week is the index's week, not the store's newest report date."""
import json

import release_week
import weekly_email_trigger as trigger
from release_week import pretty_day

INDEX = ["2026-12-08", "2026-12-01"]


def test_a_mid_week_report_does_not_move_the_week():
    assert release_week.charted_week("2026-12-14", INDEX) == "2026-12-08"


def test_the_friday_report_moves_it():
    assert release_week.charted_week("2026-12-16", ["2026-12-16", *INDEX]) == "2026-12-16"


def test_no_answer_from_the_store_stays_no_answer():
    assert release_week.charted_week(None, INDEX) is None
    assert release_week.charted_week("2026-12-14", []) is None


def test_the_weekly_email_goes_out_once_across_both_releases(tmp_path):
    """The sequence the cutover produces: Friday, Wednesday's extra, Friday."""
    ledger = tmp_path / "weekly_email.json"
    ledger.write_text(json.dumps({"last_sent_week": "2026-12-08"}))
    env = {"COT_WEEKLY_EMAIL": "1", "COT_WEEKLY_EMAIL_STATE": str(ledger)}
    sent = []

    def tick(store_date, dates):
        return trigger.maybe_send(release_week.charted_week(store_date, dates),
                                  env=env, send=lambda: sent.append(store_date))

    assert tick("2026-12-14", INDEX) == "already-sent"
    assert tick("2026-12-16", ["2026-12-16", *INDEX]) == "sent"
    assert tick("2026-12-21", ["2026-12-16", *INDEX]) == "already-sent"
    assert sent == ["2026-12-16"]


def test_the_badge_names_the_mid_week_report_beside_the_week():
    assert (release_week.badge_text("2026-12-14", "2026-12-08")
            == "CFTC Data Release: 2026-12-08 (mid-week 2026-12-14)")
    assert (release_week.badge_text("2026-12-16", "2026-12-16")
            == "CFTC Data Release: 2026-12-16")
    assert release_week.badge_text("2026-12-16", None) == "CFTC Data Release: 2026-12-16"


def test_the_email_names_the_reports_own_weekday():
    assert pretty_day("2026-12-08") == "Tuesday December 08, 2026"
    assert pretty_day("2026-12-16") == "Wednesday December 16, 2026"
    assert pretty_day(None) == "an unknown date"


def test_the_page_captions_take_the_weekday_from_the_date():
    """Each caption for a Tuesday week and a Wednesday one: the Target Date control
    reaches both, so neither weekday can be written into the text."""
    import cotmetrics.models as models

    from pages.analytics import crowd, heatmap, scorecard
    model = models.RAW_PF
    for date, day in (("2026-12-08", "Tuesday December 08, 2026"),
                      ("2026-12-16", "Wednesday December 16, 2026")):
        assert day in heatmap.snapshot_caption(date)
        assert day in crowd.caption(date, model, [])
        assert day in scorecard.caption(date, model, [])


def test_no_page_writes_a_weekday_beside_a_report_date():
    """The guard for the pages above and any added later. Looks at string literals
    only: comments and docstrings may talk about Tuesdays."""
    import ast
    from pathlib import Path

    src = Path(release_week.__file__).parent
    found = []
    for path in src.rglob("*.py"):
        tree = ast.parse(path.read_text())
        docs = {id(n.value) for n in ast.walk(tree)
                if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
        found += [f"{path.name}:{n.lineno}" for n in ast.walk(tree)
                  if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and id(n) not in docs
                  and any(w in n.value for w in ("as of Tuesday", "as-of Tuesday",
                                                 "for Tuesday", "Tuesday close",
                                                 "Tuesday market close"))]
    assert found == []
