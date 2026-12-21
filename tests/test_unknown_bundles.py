"""A bundle path Dash never registered is a 404 with one log line, not a 500."""
import pytest
from dash.exceptions import DependencyException

import app_cot


class _StubLogger:
    def __init__(self):
        self.warnings = []

    def warning(self, msg):
        self.warnings.append(msg)


@pytest.fixture
def log(monkeypatch):
    stub = _StubLogger()
    monkeypatch.setattr(app_cot.utils, 'cot_logger', stub)
    return stub


@pytest.mark.parametrize("path", [
    # From the deployment's log, 2026-12-21: module names a crawler read out of
    # `async-export.js` and resolved as urls.
    '/_dash-component-suites/dash/dash_table/zlib/deflate.js',
    '/_dash-component-suites/dash/dash_table/zlib/inflate.js',
    # The other way Dash raises: a package it does not know at all.
    '/_dash-component-suites/nope/x.js',
])
def test_an_unregistered_bundle_is_a_quiet_404(path, log):
    resp = app_cot.app.server.test_client().get(path)
    assert resp.status_code == 404
    assert resp.headers['Cache-Control'] == 'no-store'
    assert log.warnings == [f'404 for unregistered Dash bundle path {path!r}']


def test_a_real_bundle_still_serves_and_caches(monkeypatch, log):
    # The page load below is not a visit: keep the worker thread and its lookup out.
    monkeypatch.setattr(app_cot, '_enqueue_visit', lambda *a, **k: None)
    client = app_cot.app.server.test_client()
    client.get('/')  # registers the bundle paths, as a browser's first load does
    resp = client.get('/_dash-component-suites/dash/dash_table/async-export.js')
    assert resp.status_code == 200
    assert 'immutable' in resp.headers['Cache-Control']
    assert log.warnings == []


def test_the_exception_elsewhere_is_not_swallowed():
    error = DependencyException('broken')
    with app_cot.app.server.test_request_context('/heatmap'):
        with pytest.raises(DependencyException):
            app_cot.decline_unknown_bundles(error)
