"""Which paths the app admits to serving.

`use_pages=True` registers a catch-all `/<path:path>`, so before this policy existed
EVERY url returned 200 with a full app shell -- including the few hundred PHP webshell
paths a scanner tries. These pin the membership test in both directions, because both
are costly: admit too much and the 200-to-everything problem is back; admit too little
and a real page 404s, which is a worse outage than the one being fixed.

Pure, like `price_store_verdict` in test_price_store_guard: the registry and route list
are passed in, so nothing here needs a Dash app or a store.
"""
import pytest

from routing import (
    BEACON_PATH,
    cache_policy,
    external_page_path,
    is_known_path,
    is_vendor_sourcemap,
    not_found_page,
)

# What the live app carries, as of the page registry at the time of writing. The nested
# and the underscored ones are the interesting entries: a naive "one path segment"
# guard passes the flat ones and breaks these. '/graphs' is a `redirect_from`
# alias of /analysis rather than a page, but app_cot folds redirect aliases into
# the same list it hands this function, so it belongs here: an old bookmark must
# reach the shell for the client router to forward it.
PAGES = ['/', '/aggregation', '/analysis', '/categories', '/exposure', '/graphs',
         '/heatmap', '/oi_alignment', '/positioning', '/setups', '/strip',
         '/citpy', '/citpy/view', '/about', '/admin', '/options', '/raw_data']

# `app.routes` as Dash builds it: the index plus its own endpoints.
DASH_ROUTES = ['/', '/_dash-layout', '/_dash-dependencies', '/_dash-update-component',
               '/_reload-hash', '/_favicon.ico']


def known(path):
    return is_known_path(path, PAGES, DASH_ROUTES)


# ── what must keep working ────────────────────────────────────────────────────

@pytest.mark.parametrize("path", PAGES)
def test_every_registered_page_is_served(path):
    assert known(path)


@pytest.mark.parametrize("path", DASH_ROUTES)
def test_every_dash_route_is_served(path):
    """Blocking these would break the app rather than merely mislabel a probe:
    `_dash-update-component` is every callback."""
    assert known(path)


@pytest.mark.parametrize("path", ['/exposure/', '/citpy/view/', '/'])
def test_a_trailing_slash_is_the_same_page(path):
    """Dash's client-side router treats the two spellings as one page. If the guard
    disagreed, a url a person can reach by typing it would 404 while the same page
    loaded without the slash."""
    assert known(path)


@pytest.mark.parametrize("path", [
    '/assets/style.css',
    '/static/x.js',
    '/_dash-component-suites/dash/dcc/async-graph.js',
    '/_dash-component-suites/plotly/package_data/plotly.min.js',
])
def test_generated_and_static_content_is_left_to_dash(path):
    """Membership stops at the prefix. Enumerating fingerprinted asset filenames would
    have to track a hash that changes on every dependency bump."""
    assert known(path)


@pytest.mark.parametrize("path", ['/favicon.ico', '/_favicon.ico'])
def test_the_browsers_automatic_favicon_request_is_not_a_probe(path):
    """Requested by every browser without being in the page registry."""
    assert known(path)


@pytest.mark.parametrize("path", ['/confirm', '/unsubscribe',
                                  '/robots.txt', '/sitemap.xml',
                                  '/weekly', '/weekly/2026-08-25',
                                  '/seen.gif'])
def test_the_flask_route_endpoints_are_served(path):
    """Plain Flask routes on app.server (see app_cot), which `app.routes` does
    not list; without this membership every link in a subscription email 404s
    and every crawler is told the site has no robots policy or sitemap."""
    assert known(path)


@pytest.mark.parametrize("path", ['/weekly/latest', '/weekly/2026-8-25',
                                  '/weekly/2026-08-25/extra',
                                  '/weeklyreports'])
def test_weekly_lookalikes_are_not_served(path):
    """The guard admits the weekly family by date SHAPE only. Anything else
    under /weekly must 404 here rather than fall through to the Dash catch-all
    and come back as a 200 app shell (the exact hole the guard exists for)."""
    assert not known(path)

# ── what must not ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    '/shell.php', '/wp-is.php', '/xxx.php', '/404.php', '/mail.php', '/x7.php',
    '/wp-admin/', '/.env', '/config.json', '/totally-bogus-xyz',
])
def test_scanner_traffic_is_not_served(path):
    """Real paths from one hour of this deployment's access log, every one of which
    used to return 200 and a full app shell."""
    assert not known(path)


def test_a_page_prefix_does_not_admit_everything_under_it():
    """`/exposure` being real must not make `/exposure/../etc` or an arbitrary child
    real. Only the registry decides, and no page declares a path template."""
    assert not known('/exposure/../etc')
    assert not known('/exposure/anything')


def test_an_empty_page_path_is_ignored():
    """`page_registry` entries can carry `path=None`. Such an entry must not collapse
    to '/' and quietly make the root match for the wrong reason."""
    assert not is_known_path('/nope', [None, ''], [])


# ── vendor source maps ────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    # Real paths from the deployment's log, each of which drew a 500 with a full
    # traceback: never registered (deps/, dbc) and registered-but-not-shipped
    # (dash_renderer). Both fingerprinted and bare spellings arrive.
    '/_dash-component-suites/dash/deps/react@18.v4_3_0m1784676627.3.1.min.js.map',
    '/_dash-component-suites/dash/deps/polyfill@7.12.1.min.js.map',
    '/_dash-component-suites/dash_bootstrap_components/_components/dash_bootstrap_components.min.js.map',
    '/_dash-component-suites/dash/dash-renderer/build/dash_renderer.v4_3_0m1784676627.min.js.map',
    '/_dash-component-suites/dash/dash_table/bundle.js.map',
])
def test_vendor_sourcemaps_are_declined(path):
    assert is_vendor_sourcemap(path)


@pytest.mark.parametrize("path", [
    # The bundles themselves must keep flowing, and a map under /assets/ is the app's
    # own, not a vendor's.
    '/_dash-component-suites/dash/deps/react@18.v4_3_0m1784676627.3.1.min.js',
    '/_dash-component-suites/plotly/package_data/plotly.min.js',
    '/assets/clientside.js.map',
])
def test_only_vendor_maps_are_declined(path):
    assert not is_vendor_sourcemap(path)


# ── the body ──────────────────────────────────────────────────────────────────

def test_the_404_body_is_small_and_navigable():
    """Not the Dash shell: ~10 KB of app payload per probe is the cost being avoided,
    and the person who mistyped a url still needs a way back."""
    body = not_found_page('#1a1a1a', '#ABB8C9', '#E2E8F0')
    assert len(body) < 2000
    assert 'href="/"' in body
    assert '404' in body


# ── the external-page beacon ──────────────────────────────────────────────────

def test_the_beacon_logs_only_allowlisted_pages():
    """`p` is a query value anyone can write. The log records the path the
    allowlist names for it, never the value itself."""
    assert external_page_path('dbmf') == '/dbmf'
    assert external_page_path('orr') == '/orr'
    assert external_page_path('roundhill') == '/roundhill'
    assert external_page_path('ahlt') == '/ahlt'
    assert external_page_path('surveys') == '/surveys'
    # internals.bluemagicai.com, counted under the old app page's own path.
    assert external_page_path('internals') == '/internals'
    assert external_page_path('allw') == '/allw'
    assert external_page_path('kmlm') == '/kmlm'
    assert external_page_path('trend') == '/trend'
    assert external_page_path('etf') == '/etf'
    for key in ['', None, 'DBMF', '/dbmf', 'ORR', 'AHLT', 'shell.php', '<script>']:
        assert external_page_path(key) is None, key


def test_the_beacon_is_never_cached():
    """A cached pixel is a document load that never reached the log."""
    assert cache_policy(BEACON_PATH, False, 'image/gif') == 'no-store'


def test_the_consensus_signup_page_is_served_and_matches_the_sites_link():
    import routing
    """The static consensus site links this path; the guard must admit it and the
    page's link must point at it, or every 'Get it by email' click 404s."""
    import consensus_page
    assert known(routing.CONSENSUS_SUBSCRIBE_PATH)
    assert consensus_page.SUBSCRIBE_URL.endswith(routing.CONSENSUS_SUBSCRIBE_PATH)
    page = routing.consensus_subscribe_page("#000", "#ccc", "#fff", "Done <ok>")
    assert 'action="/subscribe/consensus"' in page and 'name="website"' in page
    assert "Done &lt;ok&gt;" in page
