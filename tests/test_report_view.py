"""Which reports a request reads, and what must stay on the Friday ones regardless."""
import cotmetrics.cadence as cadence
import flask
import pytest

import crowd_email
import report_view
import weekly_reports


@pytest.mark.parametrize("path, cookie, expected", [
    ("/", None, cadence.LATEST),
    ("/_dash-update-component", None, cadence.LATEST),
    ("/_dash-update-component", "friday", cadence.WEEKLY),
    ("/", "garbage", cadence.LATEST),
    ("/weekly", None, cadence.WEEKLY),
    ("/weekly/2026-12-08", None, cadence.WEEKLY),
    ("/weeklyish", None, cadence.LATEST),
    ("/sitemap.xml", None, cadence.WEEKLY),
])
def test_cadence_for(path, cookie, expected):
    assert report_view.cadence_for(path, cookie) == expected


@pytest.fixture
def client():
    server = flask.Flask(__name__)
    report_view.install(server)
    server.route("/which")(cadence.current_cadence)
    return server.test_client()


def test_a_request_reads_its_own_cookie_and_leaves_nothing_behind(client):
    assert client.get("/which").text == cadence.LATEST
    client.set_cookie(report_view.COOKIE, report_view.FRIDAY)
    assert client.get("/which").text == cadence.WEEKLY
    client.delete_cookie(report_view.COOKIE)
    assert client.get("/which").text == cadence.LATEST
    assert cadence.current_cadence() == cadence.WEEKLY, "the thread is reused"


def test_the_email_and_weekly_pages_read_friday_reports_from_any_request(monkeypatch):
    """The admin button sends from a request, where the default is the latest report."""
    seen = []

    class Indexer:
        def get_available_dates(self):
            seen.append(cadence.current_cadence())
            return []

        def get_asset_classes(self):
            seen.append(cadence.current_cadence())
            raise LookupError("far enough")

    monkeypatch.setattr(weekly_reports, "get_indexer", Indexer)
    monkeypatch.setattr("cotmetrics.indexer.get_indexer", Indexer)
    with cadence.use_cadence(cadence.LATEST):
        weekly_reports.published_weeks()
        with pytest.raises(LookupError):
            crowd_email.current_edition()
    assert seen == [cadence.WEEKLY, cadence.WEEKLY]


def test_the_app_installs_the_view_and_offers_both():
    import app_cot
    menu = [c for c in app_cot.navbar.children[0].children[1].children
            if getattr(c, "id", None) == "report_view_menu"][0]
    assert [i.id for i in menu.children] == ["report_view_latest", "report_view_weekly"]
    assert cadence.latest_enabled()
    hooks = [f.__name__ for f in app_cot.app.server.before_request_funcs[None]]
    assert hooks.index("set_cadence") < hooks.index("reject_unknown_paths")
