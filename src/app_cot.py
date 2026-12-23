import os
import queue
import secrets
import threading

import cotmetrics.cadence as cadence
import cotmetrics.contracts as contracts
import cotmetrics.models as models
import cotmetrics.utils as utils
import dash
import dash_bootstrap_components as dbc
import requests
from cotmetrics.database import cotDatabase
from cotmetrics.indexer import get_indexer
from dash import Dash, Input, Output, State, dcc, html, no_update
from dash.exceptions import DependencyException
from flask import request
from flask_compress import Compress

import release_week
import report_view
import routing
import timeline_site
import visitors
import viz_constants as vc
import watchlist_site
from components import controls, sentiment_static

utils.launch_logger.warning("Launch app_cot")

# Equity index futures read the E-mini alone by default here, which is how CMR and
# most COT readers count them. The package default stays the combined series (E-mini
# + full-size + micro), because that is what the NPF research and the livebook paper
# book were validated on; this only changes what this app shows. The combined series
# is still here, as its own asset class ("Equities Combined") whose markets every grid
# can show beside the E-minis. See cotmetrics.contracts. Set before anything builds
# the indexer, which is when the class is added.
contracts.set_default_contracts(contracts.EMINI)
contracts.enable_combined_class()
cadence.enable_latest()

app = Dash(
    __name__,
    use_pages=True,
    # The served <title> fallback and the og:title for any page without its own.
    # It was the framework default, so every Google result for the site was
    # headlined "Dash"; per-page titles are swapped in by the interpolate_index
    # wrapper below.
    title='COT Analyzer | Free Commitments of Traders Charts & Signals',
    external_stylesheets=[
        dbc.themes.DARKLY,
        # The `bi bi-*` classes used across the pages are Bootstrap Icons, which DARKLY
        # does not carry. Without this every one of them rendered as a zero-width empty
        # element: the Home hero and screener headers, the download buttons on the
        # options and positioning pages. They had never displayed.
        dbc.icons.BOOTSTRAP,
        "https://cdn.jsdelivr.net/npm/ag-grid-community/styles/ag-theme-quartz.css"
    ],
    external_scripts=[
        "https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js"
    ],
    suppress_callback_exceptions=True,
)
server = app.server
Compress(server)

# The admin session. The admin page used to "log in" by putting the string
# "AUTHORIZED" in a browser-side dcc.Store and having its callbacks check that
# value, but a callback's Inputs are whatever the request body says they are: one
# POST to /_dash-update-component carrying that string, and no password, returned
# the visitor log and the server log tail. The restart, poll and send buttons did
# not check even that. Measured 2026-10-29 against a local run.
#
# Now a correct password sets a flag in Flask's session, a cookie the SERVER signs
# with this key, and every admin callback checks it server-side (pages.system.admin
# `_require_admin`). The browser store survives only to toggle which half of the page
# is visible; it is never trusted.
#
# The key defaults to random per process, which is right for the deployment as it
# stands: one process (`python3 src/main.py`), so a login lasts until the next
# restart and nothing else needs configuring. Set COT_ADMIN_SESSION_KEY in .env if
# that ever becomes more than one worker, or every worker but the one that signed
# the cookie will refuse it.
server.secret_key = os.environ.get('COT_ADMIN_SESSION_KEY') or secrets.token_hex(32)
# HttpOnly: no page script can read the cookie. Lax: a cross-site POST does not
# carry it, which is the CSRF half. Not Secure, because local runs are plain http
# and a Secure cookie would make the admin login silently fail there; the deployed
# site is https-only behind nginx, so in production it travels over TLS regardless.
server.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')


# The one crawlable sentence-and-links block a Dash app can honestly serve. The
# shell used to carry ~69 characters of visible text: everything on every page
# arrives via scripts and callbacks, which a crawler that renders no JS reads as
# an empty site. <noscript> is the honest vehicle (it is exactly the content a
# non-rendering client should get, and doubles as the no-JS experience), and the
# links give a crawler the public pages to walk even before the sitemap.
_NOSCRIPT_BLOCK = '''<noscript>
            <h1>COT Analyzer</h1>
            <p>Free weekly Commitments of Traders (COT) analysis for 40+
            futures markets: positioning indexes, a signal heatmap, crowding
            boards, dollar exposure and per-market charts, updated with every
            CFTC release. This application requires JavaScript.</p>
            <p><a href="/">Crowdedness Board</a> ·
            <a href="/setups">Setups &amp; Screener</a> ·
            <a href="/heatmap">Signal Heatmap</a> ·
            <a href="/strip">Crowding Strip</a> ·
            <a href="/scorecard">Asset Class Scorecard</a> ·
            <a href="/exposure">Dollar Exposure</a> ·
            <a href="/oi_alignment">Open Interest Charts</a> ·
            <a href="/analysis">Market Charts</a> ·
            <a href="/divergence">Model Divergence</a> ·
            <a href="/weekly">Weekly Reports</a> ·
            <a href="/about">Guide</a></p>
        </noscript>'''

_GOATCOUNTER_BLOCK = '''<script>
            window.goatcounter = {no_onload: true};
            (function () {
                var count = function () {
                    if (window.goatcounter.count) {
                        window.goatcounter.count({path: location.pathname});
                    }
                };
                window.addEventListener('load', function () { setTimeout(count, 1); });
                var push = history.pushState;
                history.pushState = function () {
                    push.apply(history, arguments);
                    count();
                };
                window.addEventListener('popstate', count);
            })();
        </script>
        <script data-goatcounter="__GC_ORIGIN__/count" async src="__GC_ORIGIN__/count.js"></script>'''


def index_template(goatcounter_origin=None):
    """Dash's stock index template plus the noscript block, plus GoatCounter when
    a deployment opts in.

    One builder for both cases, because `index_string` replaces the whole
    template: two hand-maintained copies is how the analytics one silently
    misses the next head change. The GoatCounter half needs two scripts because
    Dash is a single-page app: count.js on its own counts the document load and
    then never again (navigation is pushState), so the hook re-counts on every
    pushState and popstate, exactly the transitions the client router makes.
    """
    tracker = (_GOATCOUNTER_BLOCK.replace('__GC_ORIGIN__', goatcounter_origin)
               if goatcounter_origin else '')
    return '''<!DOCTYPE html>
<html lang="en">
    <head>
        {%metas%}
        <title>{%title%}</title>
        <meta name="theme-color" content="#1a1a1a">
        <link rel="manifest" href="/manifest.webmanifest">
        <link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
        {%favicon%}
        {%css%}
    </head>
    <body>
        __NOSCRIPT__
        {%app_entry%}
        <footer>
            {%config%}
            {%scripts%}
            {%renderer%}
        </footer>
        __TRACKER__
        <script>
            if ('serviceWorker' in navigator) {
                navigator.serviceWorker.register('/sw.js');
            }
        </script>
    </body>
</html>'''.replace('__NOSCRIPT__', _NOSCRIPT_BLOCK).replace('__TRACKER__', tracker)


# Client-side analytics are opt-in per deployment: set GOATCOUNTER_URL to the origin
# of a GoatCounter instance (e.g. https://stats.example.com, no trailing path) in .env
# and every served page reports to it. Unset, nothing loads and nothing tracks.
# run-local.sh does not set it, so local work stays untracked.
_goatcounter_origin = os.getenv('GOATCOUNTER_URL')
app.index_string = index_template(
    _goatcounter_origin.rstrip('/') if _goatcounter_origin else None)


# The served <title> tag, per page. Dash Pages puts each page's title into
# og:title and document.title, but the HTML <title> it SERVES is always
# app.title: the one string a search result is headlined by was the same on
# every page. This swaps in the registered page title for the exact path being
# served; unknown paths (and pages without titles) keep the app default.
_original_interpolate_index = app.interpolate_index


def _interpolate_index_with_page_title(**kwargs):
    try:
        path = routing._normalize(request.path)
        for page in dash.page_registry.values():
            if page.get('title') and routing._normalize(page.get('path') or '') == path:
                kwargs['title'] = page['title']
                break
    except Exception:
        pass  # serving the default title beats failing the index
    return _original_interpolate_index(**kwargs)


app.interpolate_index = _interpolate_index_with_page_title


# Before any handler that might read the index.
report_view.install(app.server)


@app.server.before_request
def reject_unknown_paths():
    """Answer 404 for paths that match no page, instead of 200 with the app shell.

    The membership test and the body live in `routing`; see that module for why the
    catch-all makes every url a 200 by default. What belongs here is the ordering:
    registered BEFORE `record_visit` deliberately. Flask runs before_request handlers in
    registration order and stops at the first that returns a response, so this position
    is what keeps a probe out of the visitor DB and, more to the point, out of the
    third-party geolocation lookup `record_visit` performs on every logged request.

    The registry and route list are read per request rather than captured at import, so
    a page added later is served without touching this function.
    """
    page_paths = [page.get('path') for page in dash.page_registry.values()]
    if routing.is_known_path(request.path, page_paths, app.routes):
        return None
    body = routing.not_found_page(
        vc.BACKGROUND_COLOR, vc.TEXT_COLOR, vc.BRIGHTER_TEXT_COLOR)
    return body, 404, {'Content-Type': 'text/html; charset=utf-8'}


# The two email-link endpoints. Plain Flask routes, not Dash pages: each is
# clicked once from an inbox and its whole answer is a sentence, so a themed
# static page beats shipping the app shell (routing.message_page). The token in
# the URL is the entire authentication; see `subscribers` for its lifecycle.
# Both paths are named in routing.EXTRA_PATHS so `reject_unknown_paths` admits
# them.

def _link_page(title, body, status=200):
    page = routing.message_page(title, body, vc.BACKGROUND_COLOR, vc.TEXT_COLOR,
                                vc.BRIGHTER_TEXT_COLOR)
    return page, status, {'Content-Type': 'text/html; charset=utf-8'}


# The install surface: the manifest and the service worker, both from the
# ROOT because a worker's scope cannot exceed its own path (under /assets/ it
# could only control /assets/). Content lives in src/pwa.py with the argument
# for why the worker caches nothing.

@app.server.route('/manifest.webmanifest')
def pwa_manifest():
    import pwa
    return (pwa.manifest_json(), 200,
            {'Content-Type': 'application/manifest+json'})


@app.server.route('/sw.js')
def pwa_service_worker():
    import pwa
    return (pwa.SERVICE_WORKER, 200,
            {'Content-Type': 'application/javascript; charset=utf-8'})


# The crawler endpoints. `subscribers.base_url` is the one place the public
# origin is stated (COT_PUBLIC_BASE_URL), so the sitemap and the emails can
# never disagree about where the site lives. Both paths are in
# routing.EXTRA_PATHS so the unknown-path guard admits them.

@app.server.route('/robots.txt')
def robots_txt():
    import subscribers
    return (routing.robots_txt(subscribers.base_url()), 200,
            {'Content-Type': 'text/plain; charset=utf-8'})


@app.server.route('/sitemap.xml')
def sitemap_xml():
    import subscribers
    import weekly_reports
    lastmod = None
    try:
        dates = get_indexer().get_available_dates()
        lastmod = dates[0] if dates else None
    except Exception:
        pass  # a sitemap without lastmod beats a 500 to a crawler
    paths = [page.get('path') for page in dash.page_registry.values()]
    # The weekly report pages, each dated with its own release week. The index
    # moves whenever a new week publishes, so it carries the shared lastmod.
    weeks = weekly_reports.published_weeks()
    extra = ([('/weekly', lastmod)] if weeks else []) + \
        [(f'/weekly/{week}', week) for week in weeks]
    return (routing.sitemap_xml(subscribers.base_url(), paths, lastmod, extra),
            200, {'Content-Type': 'application/xml; charset=utf-8'})


# The weekly report pages: server-rendered, script-free HTML, because their
# whole reason to exist is being readable by crawlers and no-JS clients (see
# weekly_reports). The unknown-path guard admits them via routing.WEEKLY_RE in
# date shape only; a well-formed week outside the published window 404s here.

@app.server.route('/weekly')
def weekly_index():
    import weekly_reports
    return (weekly_reports.index_page(), 200,
            {'Content-Type': 'text/html; charset=utf-8'})


@app.server.route('/weekly/<week>')
def weekly_report(week):
    import weekly_reports
    page = weekly_reports.report_page(week)
    if page is None:
        return _link_page("Not published",
                          "No weekly report is published for this date.",
                          status=404)
    return page, 200, {'Content-Type': 'text/html; charset=utf-8'}


@app.server.route('/consensus')
def consensus_redirect():
    """The short address of the consensus snapshot, which is a static site of its own
    (consensus.bluemagicai.com, docs/consensus-publishing.md), published by cron like the
    other monitors. Admitted by routing.EXTRA_PATHS."""
    from flask import redirect
    return redirect(routing.CONSENSUS_URL, code=301)


@app.server.route('/graphs')
def graphs_redirect():
    """The market grid's old address, from before it merged into /analysis.

    An explicit 301 rather than Dash's `redirect_from`, because that mechanism
    redirects to the bare page path and cannot say WHICH view the old address
    meant: a /graphs bookmark is a request for the market grid, not for
    whatever /analysis opens on.
    """
    from flask import redirect
    return redirect('/analysis?view=grid', code=301)


@app.server.route('/crowd')
def crowd_redirect():
    """The Crowdedness Board's old address, from before it became the landing page.

    The query string rides along, which is the whole reason this is a route
    rather than a line in a redirect table: every weekly email ever sent links
    `/crowd?date=<week>`, and dropping the date would land a reader on the
    current week while telling them it is the one the email was about.
    """
    from flask import redirect
    query = request.query_string.decode()
    return redirect('/?' + query if query else '/', code=301)


@app.server.route('/internals')
def internals_redirect():
    """Market Internals' old address, from before it became a site of its own.

    The page is now a static file at internals.bluemagicai.com
    (docs/internals-publishing.md), published by cron like the other monitors,
    and this app no longer draws it. A 301 so bookmarks, search results and the
    links in older monitor pages keep working.
    """
    from flask import redirect
    return redirect(routing.INTERNALS_URL, code=301)


@app.server.route('/confirm')
def confirm_subscription():
    import subscribers
    list_name = request.args.get('list') or subscribers.LIST_COT
    if list_name not in subscribers.LISTS:
        return _link_page("Link not recognized",
                          "This confirmation link is not valid.", status=404)
    email = subscribers.confirm(request.args.get('token'), list_name=list_name)
    if email:
        return _link_page(
            "Subscription confirmed",
            f"{email} will receive {subscribers.LIST_TITLES[list_name]} "
            f"{subscribers.LIST_WHEN[list_name]}. Every email carries an "
            f"unsubscribe link.")
    return _link_page("Link not recognized",
                      "This confirmation link is not valid.", status=404)


@app.server.route('/unsubscribe')
def unsubscribe_subscription():
    import subscribers
    list_name = request.args.get('list') or subscribers.LIST_COT
    if list_name not in subscribers.LISTS:
        return _link_page("Link not recognized",
                          "This unsubscribe link is not valid.", status=404)
    email = subscribers.unsubscribe(request.args.get('token'), list_name=list_name)
    if email:
        return _link_page("Unsubscribed",
                          f"{email} will receive no further emails of "
                          f"{subscribers.LIST_TITLES[list_name]}.")
    return _link_page("Link not recognized",
                      "This unsubscribe link is not valid.", status=404)


# The consensus email's signup page (subscribers.LIST_CONSENSUS). The consensus site
# is static, so its "Get it by email" link lands here. The same promises as the COT
# form (components.subscribe): double opt-in, the per-address rate limit, and the
# same answer whether or not the address is already subscribed, so the form can
# neither bombard nor probe an address.
@app.server.route(routing.CONSENSUS_SUBSCRIBE_PATH, methods=['GET', 'POST'])
def consensus_subscribe():
    import subscribers

    def page(message="", status=200):
        body = routing.consensus_subscribe_page(
            vc.BACKGROUND_COLOR, vc.TEXT_COLOR, vc.BRIGHTER_TEXT_COLOR, message)
        return body, status, {'Content-Type': 'text/html; charset=utf-8'}

    if request.method == 'GET':
        return page()
    sent = ("Check that inbox: if the address is not already subscribed, a "
            "confirmation link is on its way.")
    if request.form.get('website'):
        return page(sent)  # the honeypot: a bot filled the hidden box
    ip = visitors.client_ip(request.headers.get("X-Forwarded-For"), request.remote_addr)
    if not subscribers.allow_attempt(ip):
        return page("Too many attempts from your address; try again in an hour.", 429)
    raw = request.form.get('email')
    status, token = subscribers.subscribe(raw, list_name=subscribers.LIST_CONSENSUS)
    if status == "invalid":
        return page("That does not look like an email address.", 400)
    if status == "pending":
        try:
            subscribers.send_confirmation(subscribers.normalize_email(raw), token,
                                          list_name=subscribers.LIST_CONSENSUS)
        except Exception as e:
            utils.cot_logger.error(f"consensus subscribe: confirmation failed: {e}")
            return page("Sorry, the confirmation email could not be sent. Please try "
                        "again later.", 503)
    return page(sent)


# The private timeline dashboard: two routes, gated on the admin login. See
# `timeline_site` for what each answer is and why.
def _timeline_not_found():
    body = routing.not_found_page(
        vc.BACKGROUND_COLOR, vc.TEXT_COLOR, vc.BRIGHTER_TEXT_COLOR)
    return body, 404, {'Content-Type': 'text/html; charset=utf-8'}


timeline_site.register(
    app.server, _timeline_not_found,
    lambda: _link_page("Log in first", timeline_site.LOGIN_BODY, status=403))

# The private weekly watchlist: the same two routes and the same gate (`watchlist_site`).
watchlist_site.register(
    app.server, _timeline_not_found,
    lambda: _link_page("Log in first", watchlist_site.LOGIN_BODY, status=403))


@app.server.after_request
def set_cache_policy(response):
    """Apply `routing.cache_policy`; see it for what is set and what it measured."""
    policy = routing.cache_policy(request.path, bool(request.args.get('m')),
                                  response.content_type or '')
    # The year-long policy is for the file, not for the news that it was missing: a
    # bundle that 404s mid-deploy must not stay a 404 in that browser for a year.
    if policy and 'immutable' in policy and response.status_code >= 400:
        policy = 'no-store'
    if policy:
        response.headers['Cache-Control'] = policy
    return response


@app.server.before_request
def decline_vendor_sourcemaps():
    """Answer 404 for source-map requests Dash would 500 on; see `is_vendor_sourcemap`.

    Registered after `reject_unknown_paths` (the prefix admits these paths) and before
    `record_visit`, though the ignore list below also covers them: a devtools asset
    fetch should never reach the geolocation lookup.
    """
    if routing.is_vendor_sourcemap(request.path):
        return '', 404
    return None


@app.server.errorhandler(DependencyException)
def decline_unknown_bundles(error):
    """Answer 404 for a component-suite path Dash never registered, not a 500.

    Crawlers scrape anything path-shaped out of the bundles: `async-export.js` carries
    the module names of its zip library, so `dash_table/zlib/deflate.js` gets requested
    although no such file exists. Dash raises, which cost a traceback plus its whole
    path registry in the log per request.

    One WARNING line remains, because the same exception is what a bundle genuinely
    missing after a Dash upgrade looks like, and `DropScannerNoise` hides the 404's
    access line. Anywhere but a bundle url the exception is a real fault: re-raise.
    """
    if not request.path.startswith('/_dash-component-suites/'):
        raise error
    utils.cot_logger.warning(f'404 for unregistered Dash bundle path {request.path!r}')
    return '', 404


# ── visit capture ─────────────────────────────────────────────────────────────
#
# Two kinds of row, written through one queue:
#
# - 'landing': a document GET, captured by the before_request hook below. The only
#   moment the EXTERNAL referrer exists, and for a single-page app also the only
#   HTTP-visible page event: after this, navigation is client-side.
# - 'pageview': every page the client-side router shows, captured by the callback on
#   the `url` Location further down. It fires on the initial load too, so the pageview
#   stream alone is the complete view count and a landing row is never added to it.
#
# Nothing slow runs in the request: the hook and the callback only derive the visitor
# hash and enqueue, and a single daemon thread does the geolocation (cached per IP in
# the database, so ip-api.com is asked about an address once, not per request), the
# sqlite insert AND the journal line. The old inline version cost every logged request
# a blocking lookup against ip-api's 45/min limit.
#
# The journal line is on that list because the lookup is what decides whether the visit
# was automated at all: two of the three signals (a datacenter address, and geography)
# only exist once it has returned. Only the user-agent test is free.

_visit_queue = queue.Queue()
_visit_worker_lock = threading.Lock()
_visit_worker_started = False


def _fetch_geo(ip_addr):
    """One ip-api.com lookup: (city, country, hosting).

    ('Lookup', 'Error', False) means failed, and is NOT cached, so a later event for
    the same address retries.

    `hosting` is ip-api's datacenter/proxy flag, free-tier and returned beside city and
    country for no extra request. `fields` is explicit because the flag is not in the
    default response; naming the fields also keeps the reply small.

    It is coerced to a real bool rather than passed through, because None would mean
    "unknown" to the cache and be refetched forever. An absent field means ip-api
    answered and did not call this address hosting, which is a False, not a mystery.
    """
    try:
        response = requests.get(
            f"http://ip-api.com/json/{ip_addr}"
            "?fields=status,message,city,country,hosting",
            timeout=2).json()
        if response.get('status') == 'success':
            return (response.get('city'), response.get('country'),
                    bool(response.get('hosting')))
    except Exception:
        pass
    return "Lookup", "Error", False


def _process_visit(row, db=None, fetch=None):
    """Resolve geography, decide whether the visit was automated, write the row, log it.

    `db` and `fetch` are injectable for tests; production passes neither.

    THE LOG LINE IS EMITTED HERE, not at enqueue time, and that is the whole point of
    this function's shape. A scanner sending a browser-shaped user agent is invisible to
    `visitors.is_bot`, and the only thing that separates it from a visitor is the
    address it came from, which costs a network lookup to learn. Logging at enqueue time
    would mean logging before the answer exists.

    The cost is that the line arrives a few hundred milliseconds late on a cache miss
    and out of order with werkzeug's access line for the same request. That is a journal,
    so ordering buys nothing; being right about which lines are worth reading does.

    Suppression stays a display decision. Every visit still gets its row, and `is_bot`
    still records the verdict, so the admin page's filter sees these exactly as it sees
    a self-described crawler.
    """
    db = db if db is not None else cotDatabase
    fetch = fetch if fetch is not None else _fetch_geo
    ip_addr = row['ip']
    if ip_addr in ('', '127.0.0.1', 'localhost', '::1'):
        city, country, hosting = "Internal", "Local", False
    else:
        cached = db.get_cached_geo(ip_addr)
        hosting = db.get_cached_hosting(ip_addr)
        # Both, not either: a row cached before `hosting` existed has the geography and
        # not the flag, and refetching once is what fills it in. `cache_geo` never
        # writes NULL for an answered lookup, so that refetch happens once per address
        # rather than on every visit it makes.
        if cached is not None and hosting is not None:
            city, country = cached
        else:
            city, country, hosting = fetch(ip_addr)
            if (city, country) != ("Lookup", "Error"):
                db.cache_geo(ip_addr, city, country, hosting)

    # A datacenter address is automated traffic whatever its user agent claims. OR-ing
    # into the one flag rather than adding a second column loses nothing recoverable:
    # the row keeps both `user_agent` and `ip_address`, so which signal caught a given
    # visit is still derivable after the fact.
    bot = bool(row['is_bot'] or hosting)
    db.log_visit(ip_addr, row['path'], row['ua'], city, country,
                 kind=row['kind'], visitor_id=row['visitor_id'],
                 is_bot=bot, referrer=row['referrer'])

    line = f"IP: {ip_addr} | Path: {row['path']}"
    if bot:
        utils.cot_logger.debug(line + (" | datacenter" if hosting else " | bot"))
    else:
        utils.cot_logger.info(line)


def _visit_worker():
    while True:
        row = _visit_queue.get()
        try:
            _process_visit(row)
        except Exception as e:
            utils.cot_logger.error(f"visit worker failed on {row.get('path')}: {e}")


_REFERRER_FROM_REQUEST = object()


def _enqueue_visit(kind, path, referrer=_REFERRER_FROM_REQUEST):
    """Build a visit row from the CURRENT flask request and hand it to the worker.

    Must run inside a request context (a before_request hook or a callback, both
    qualify). The worker is started lazily rather than at import so importing this
    module (tests, tooling) starts no thread and writes nothing.

    `referrer` defaults to the request's own: kept on a landing, dropped on a
    pageview (see the row below). The beacon passes one explicitly, None
    included, because on that request the Referer header names the external
    page itself, not where its visitor came from.
    """
    global _visit_worker_started
    ip_addr = visitors.client_ip(request.headers.get('X-Forwarded-For'),
                                 request.remote_addr)
    ua = request.headers.get('User-Agent')
    bot = visitors.is_bot(ua)
    _visit_queue.put({
        'kind': kind,
        'path': path,
        'ip': ip_addr,
        'ua': ua,
        'visitor_id': visitors.visitor_id(ip_addr, ua),
        'is_bot': bot,
        # The referrer on a callback POST is just our own page url; only the
        # document load carries where the visitor actually came from.
        'referrer': ((request.referrer if kind == 'landing' else None)
                     if referrer is _REFERRER_FROM_REQUEST else referrer),
    })
    with _visit_worker_lock:
        if not _visit_worker_started:
            threading.Thread(target=_visit_worker, daemon=True,
                             name='visit-worker').start()
            _visit_worker_started = True
    # No logging here. The line moved to `_process_visit`, which is the first place
    # that knows whether the address is a datacenter one; see the note there.


@app.server.before_request
def record_visit():
    # Ignore internal Dash endpoints and per-page-load asset fetches. The component
    # suites matter beyond log noise: a single page load requests over a dozen of them,
    # and logging each one costs a visit-DB row and an ip-api.com lookup against that
    # service's 45/min limit, starving the lookups for the page views the log is for.
    ignored_paths = [
        '/_dash-layout',
        '/_dash-dependencies',
        '/_dash-update-component',
        '/_dash-component-suites/',
        '/assets/',
        '/favicon.ico',
        '/_favicon.ico',
        # The external-page beacon logs its OWN rows (below); the request that
        # carries it is not a visit to this site.
        routing.BEACON_PATH,
        # The timeline page's own data fetches: the page load is the visit.
        timeline_site.PATH + '/data/',
        watchlist_site.PATH + '/data/',
    ]

    if not any(request.path.startswith(path) for path in ignored_paths):
        _enqueue_visit('landing', request.path)


@app.server.route(routing.BEACON_PATH)
def external_page_beacon():
    """Log a view of a page served from another origin; see routing.BEACON_PATH.

    The DBMF dashboard is a static page on GitHub Pages: no server, no hook, no
    access log. It loads this pixel once per document load with `p` naming the
    page and `r` carrying its `document.referrer`, and the result is exactly the
    pair of rows one of this app's own document loads produces: a 'landing'
    carrying the referrer and a 'pageview' that the admin page counts (the two
    kinds are never summed; see the visit-capture note above). Everything after
    the enqueue is shared: the forwarded client address, the daily visitor hash,
    the geolocation cache, the datacenter flag. A visitor who opens both sites
    on one day is therefore one visitor id across them.

    `p` is matched against an allowlist and `r` is cleaned, because both are
    query values anyone can write. An unlisted `p` still gets the pixel: the
    answer is for the browser, and there is nothing to tell a stranger.
    """
    path = routing.external_page_path(request.args.get('p'))
    if path:
        _enqueue_visit('landing', path,
                       referrer=visitors.clean_referrer(request.args.get('r')))
        _enqueue_visit('pageview', path)
    return routing.PIXEL_GIF, 200, {'Content-Type': 'image/gif'}


#: The Views menu: the cross-market boards. Scorecard leads. It is login-gated, so
#: its entry is hidden for a public request (show_private_nav), whose menu then
#: starts at Heatmap.
_VIEW_PAGES = (
    ("Scorecard", "/scorecard"),
    ("Heatmap", "/heatmap"),
    ("Strip", "/strip"),
)

# The dropdown pages, as data, so the items and the active-state wiring below
# can never disagree about what is in the menus. About is absent on purpose: it
# is a top-level link, because a first-time visitor looks for it by name.
#
# Ordered per-market first (one market, several lenses), then cross-market, then
# the raw table and the reports. OI Alignment used to be top-level on the
# argument that it is the second page most visits reach; it comes back here
# because of HOW they reach it, which is by clicking a market on a board or
# following a deep link, never by hunting the navbar for it.
_ANALYTICS_PAGES = (
    ("Asset Analysis", "/analysis"),
    ("OI Alignment", "/oi_alignment"),
    ("Exposure", "/exposure"),
    ("Divergence", "/divergence"),
    ("Aggregation", "/aggregation"),
    ("Disagg / TFF", "/categories"),
    ("Table", "/positioning"),
)

#: Server-rendered pages reachable from the same menu. Kept apart from
#: _ANALYTICS_PAGES because they need external_link=True: they are Flask
#: routes the Dash router does not know.
_ANALYTICS_STATIC_PAGES = (
    ("Weekly Reports", "/weekly"),
)

#: The Monitors menu: daily reads of what the market and other people's books
#: are doing, as against the weekly CFTC positioning the rest of the app is
#: built on. They are not under Analytics because Analytics is the COT data cut
#: several ways, and a managed-futures ETF's holdings table is not that cut.
#: Every entry is off-origin now: Market Internals was the last in-app one, and
#: it is a site of its own since 2026-11-11 (first in the list below; /internals
#: 301s to it). The consensus snapshot (2026-12-16) is one too, and /consensus
#: 301s to it the same way. The local and login-gated pages (/sentiment, /news-failure) are
#: deliberately not listed: they are reached from their own header row once
#: logged in, not advertised in the menu (2026-12-02).

#: The fund-book dashboards, on ANOTHER origin: static GitHub Pages sites, one
#: subdomain each, with no server of their own (the same pages the view
#: beacon exists for; see routing.BEACON_PATH). Absolute urls, so
#: external_link=True is load-bearing rather than the convenience it is for
#: /weekly: without it dbc hands the click to the Dash router, which cannot
#: leave the origin and answers with the SPA's own 404. They open in a new tab
#: because they are a different site, and losing this app's state to reach a
#: holdings table is a poor trade.
#:
#: Grouped into sub-menus (2026-12-15), because ten entries in one list hid which
#: of them answer the same question. Market is the context reads, none of them one
#: fund's book: the tape, fund share counts across 50 ETFs, and the surveys. The
#: trend books sit together with their side-by-side summary first, since DBMF, AHLT
#: and KMLM answer one question off different funds (what is a managed-futures
#: program positioned in). Other Funds are each a question of their own: ORR is
#: long/short equity, ALLW Bridgewater's long-only risk parity book (sized, not
#: flipped), Roundhill a family of thematic funds. The monitor pages' own header row
#: makes the same split between the trend group, the funds and the context sites.
_MONITOR_GROUPS = (
    ("Market", (
        ("Market Internals", routing.INTERNALS_URL),
        ("ETF Positioning", "https://etf.bluemagicai.com/"),
        ("Investor Sentiment", "https://sentiment.bluemagicai.com/"),
    )),
    # What the crowd thinks, as against what it holds: newsletters, media, YouTube,
    # TV and retail surveys, scored weekly (consensus_page). Its own group so later
    # crowd reads (a narrative tracker, a fades page) have somewhere to go.
    ("Consensus", (
        ("Consensus Snapshot", routing.CONSENSUS_URL),
    )),
    ("Trend Followers", (
        ("Trend Following Summary", "https://trend.bluemagicai.com/"),
        ("DBMF Positioning", "https://dbmf.bluemagicai.com/"),
        ("AHLT Trend Book", "https://ahlt.bluemagicai.com/"),
        ("KMLM Trend Index", "https://kmlm.bluemagicai.com/"),
    )),
    ("Other Funds", (
        ("ORR Book", "https://orr.bluemagicai.com/"),
        ("ALLW All Weather", "https://allw.bluemagicai.com/"),
        ("Roundhill Fund Books", "https://roundhill.bluemagicai.com/"),
    )),
)

_SYSTEM_PAGES = (
    ("Options", "/options"),
    ("Admin", "/admin"),
    ("Raw Data Viewer", "/raw_data"),
)


def _new_monitor_urls():
    """The monitor sites still carrying their "New" chip (`sentiment_static.NEW_UNTIL`),
    by url, so the menu marks the same sites the monitors row does. Read when the
    layout is built, so the chip leaves the menu at the first restart after its day."""
    sites = dict(sentiment_static.SITES)
    return {sites[name] for name in sentiment_static.NEW_UNTIL
            if name in sites and sentiment_static.is_new(name)}


def _new_chip_class(href):
    """The class custom.css draws the "New" chip from, or None once its day has passed."""
    return "nav-new-after" if href in _new_monitor_urls() else None


def _nav_dropdown_item(label, href, external=False, new_tab=False):
    """One menu entry, with the id its active-state callback keys on.

    dbc.NavLink highlights itself via active="exact"; DropdownMenuItem has only a
    boolean `active`, so without this the dropdown pages were the ones the navbar
    never admitted you were on. The href rides in the id so the clientside
    callback below can compare each item against the URL without a lookup table.
    An off-origin href never equals a pathname, so those items simply never
    highlight, which is the right answer for a page on another site.

    `external` marks an entry the Dash router must not claim: a Flask route (the
    weekly report pages) or another origin entirely (the fund dashboards).
    Without it dbc client-routes the click and the SPA answers with its own 404
    for a URL it was never going to serve. `new_tab` is for the off-origin ones.
    """
    return dbc.DropdownMenuItem(
        label, href=href, external_link=external,
        target="_blank" if new_tab else None,
        className=_new_chip_class(href),
        id={'type': 'nav_dropdown_item', 'href': href})


def _nav_submenu(label, pages):
    """A named group of off-origin entries inside a dropdown.

    Bootstrap has no nested dropdown, so the opening is CSS alone (`.nav-submenu` in
    custom.css): beside the menu on hover or focus where the navbar is a row, and
    always open, indented under its name, where it is the phone's stacked list.
    toggle=False keeps a click or tap on the group's name from closing the menu.
    """
    # A group holding a new site wears the chip too, or it would be hidden until hover.
    new = any(href in _new_monitor_urls() for _name, href in pages)
    return html.Div([
        dbc.DropdownMenuItem(label, toggle=False,
                             className="nav-submenu-label" + (" nav-new-after" if new else "")),
        html.Div([_nav_dropdown_item(name, href, external=True, new_tab=True)
                  for name, href in pages],
                 className="dropdown-menu nav-submenu-items"),
    ], className="nav-submenu")


navbar = dbc.Navbar(
    (
        html.Div([
            dbc.NavbarBrand("COT Analyzer", href="/", className="navbar-title"),
            # The release line, and which reports the page is built on, side by side so
            # the choice costs the header no height and is in reach on a phone, where
            # the menus are folded away. Outside the brand link, or a click on the menu
            # would also go home.
            html.Div([
                html.Span(id='navbar_timestamp_text'),
                dbc.DropdownMenu(
                    [dbc.DropdownMenuItem(item, id=f"report_view_{view}", n_clicks=0)
                     for view, item, _short in report_view.CHOICES],
                    id="report_view_menu",
                    label=report_view.CHOICES[0][2],
                    size="sm",
                    className="report-view-menu",
                ),
            ], className="navbar-release"),
            dcc.Interval(
                id='navbar_update_interval',
                interval=5 * 60 * 1000,  # 5 minutes in msec
                n_intervals=0
            ),
        ], className="ms-3"),

        dbc.NavbarToggler(id="navbar-toggler", n_clicks=0),

        dbc.Collapse(
            dbc.Nav(
                [
                    # Home IS the Crowdedness Board; there is no separate Crowd
                    # link, and /crowd 301s here. The label stays "Home" because
                    # that is the word a visitor looks for to get back to the
                    # start, and the board is simply what the start shows.
                    dbc.NavItem(dbc.NavLink("Home", href="/", active="exact")),
                    dbc.NavItem(dbc.NavLink("Setups", href="/setups", active="exact")),
                    # The one monitor with a link of its own in the row, as well as its
                    # entry under Monitors. Off-origin like the rest of them, so
                    # external_link and a new tab, and no active state to keep.
                    dbc.NavItem(dbc.NavLink(
                        "Consensus", href=routing.CONSENSUS_URL,
                        external_link=True, target="_blank",
                        className=_new_chip_class(routing.CONSENSUS_URL))),
                    # The boards (the one-screen sweeps across every market)
                    # fold into Views so the header row stays short. Exposure
                    # and OI Alignment are per-market reads and live in
                    # Analytics with the rest of them.
                    dbc.DropdownMenu(
                        children=[_nav_dropdown_item(label, href)
                                  for label, href in _VIEW_PAGES],
                        nav=True,
                        in_navbar=True,
                        label="Views"
                    ),
                    dbc.DropdownMenu(
                        children=[_nav_dropdown_item(label, href)
                                  for label, href in _ANALYTICS_PAGES]
                                 + [_nav_dropdown_item(label, href, external=True)
                                    for label, href in _ANALYTICS_STATIC_PAGES],
                        nav=True,
                        in_navbar=True,
                        label="Analytics"
                    ),

                    dbc.DropdownMenu(
                        children=[_nav_submenu(label, pages)
                                  for label, pages in _MONITOR_GROUPS],
                        nav=True,
                        in_navbar=True,
                        label="Monitors"
                    ),

                    dbc.DropdownMenu(
                        children=[_nav_dropdown_item(label, href)
                                  for label, href in _SYSTEM_PAGES],
                        nav=True,
                        in_navbar=True,
                        label="System",
                        className="me-2"
                    ),
                    # Out of the System dropdown: a first-time visitor deciding
                    # whether to trust the site looks for About, and burying it
                    # between Admin and Raw Data Viewer said it was operator chrome.
                    dbc.NavItem(dbc.NavLink("About", href="/about", active="exact")),
                ],
                className="ms-auto",
                navbar=True,
            ),
            id="navbar-collapse",
            is_open=False,
            navbar=True,
        ),
    ),
    dark=True,
    className="w-100 navbar-custom", # Ensures the navbar spans the full width of the screen
    expand="md",
)

app.layout = html.Div(
    id="theme-container",
    className="theme-solarized-dark",
    children=[
        dbc.Container(
            [
                dcc.Store(id='session_admin_auth', storage_type='session'),
                dcc.Store(id='session_palette_theme_asset_store', storage_type='session'),
                dcc.Store(id='global_lookback_store', storage_type='session', data=controls.LOOKBACK_DEFAULT),
                dcc.Store(id='global_model_store', storage_type='session', data=models.DEFAULT_MODEL.key),
                # The as-of week, shared by every page with a Target Date the way
                # model and lookback already are: park the Heatmap on an old week
                # and the Strip, Crowd, Divergence and Positioning show the same
                # week when you arrive. None means "tracking the newest week",
                # and only an explicitly chosen OLDER week is ever stored -- the
                # distinction is what lets a Friday release move every tracking
                # page forward while a parked one stays parked (the same split
                # next_date_selection used to make per control, now made once).
                # Session, not local, for Exposure's reason: which week you are
                # reading is a fact about this visit, and a page reopened weeks
                # later still describing a stale week would be lying by default.
                dcc.Store(id='global_week_store', storage_type='session'),
                # Sink for the URL write-back below and for the per-page
                # ?asset= mirrors (controls.register_asset_link); never read.
                dcc.Store(id='url_sync_sink'),
                dcc.Store(id='theme_store', storage_type='local', data='solarized_dark'),
                # The COT week the server currently serves, republished by the navbar
                # poller below whenever it changes. Pages whose contents are pinned to
                # a report date subscribe to this so an ALREADY-OPEN tab converges
                # instead of sitting on the previous week under a badge that has moved
                # on. Deliberately NOT persisted: it describes the server's state right
                # now, and a value restored from sessionStorage would be a claim about
                # a previous one.
                dcc.Store(id='cot_release_store'),
                # Sink for the pageview logger below; never read.
                dcc.Store(id='pageview_logged'),
                # 'callback-nav', not False: False updates the address bar on a
                # callback write and stops there, which left the board pages'
                # click-to-market writing /oi_alignment into the URL while the
                # Strip kept rendering under it. 'callback-nav' makes a callback
                # write navigate client-side (pushState plus the router), which
                # is the navbar's own behaviour; browser-driven changes are
                # untouched either way.
                dcc.Location(id='url', refresh='callback-nav'),
                navbar,
                dash.page_container
            ],
            fluid=True
        )
    ]
)

@app.callback(
    Output('pageview_logged', 'data'),
    Input('url', 'pathname'),
)
def record_pageview(pathname):
    """Log every page the client-side router shows, the initial one included.

    This is the half of tracking the HTTP layer cannot see: Dash is a single-page
    app, so after the first document load, moving Home -> Heatmap -> Crowd is a
    pushState plus a callback POST, and `record_visit` above never fires again. Until
    this callback existed the visit log recorded which page people ARRIVED on and
    nothing after, and any per-page popularity read off it was wrong.

    It deliberately fires on the initial load too (no prevent_initial_call), so the
    'pageview' rows are the complete view count on their own; 'landing' rows carry
    the referrer and are never summed with them. Runs in a request context, which is
    what lets `_enqueue_visit` read the caller's IP and user agent off the POST.
    """
    if pathname:
        _enqueue_visit('pageview', pathname)
    return no_update


# Callback to toggle the collapse on small screens
@app.callback(
    Output("navbar-collapse", "is_open"),
    [Input("navbar-toggler", "n_clicks")],
    [State("navbar-collapse", "is_open")],
)
def toggle_navbar_collapse(n, is_open):
    if n:
        return not is_open
    return is_open

@app.callback(
    Output("theme-container", "className"),
    Input("theme_store", "data")
)
def update_theme(theme_value):
    if theme_value == "modern_web":
        return "theme-modern-web"
    return "theme-solarized-dark"


# ── Private nav entries ───────────────────────────────────────────────────────
#
# The login-gated pages' links, shown only to a request that may open them. The
# navbar is built once at start-up, so this is a callback on every navigation
# rather than a branch in the layout. The pages refuse a public visitor on their own
# (controls.private_page_stub); this only stops the menu pointing at a sign-in note.

@app.callback(
    Output({'type': 'nav_dropdown_item', 'href': '/scorecard'}, 'style'),
    Output({'type': 'nav_dropdown_item', 'href': '/divergence'}, 'style'),
    Input('url', 'pathname'),
)
def show_private_nav(_pathname):
    shown = {} if controls.private_allowed() else {'display': 'none'}
    return shown, shown


# ── URL deep links ────────────────────────────────────────────────────────────
#
# Two halves of one contract: a pasted link SETS the shared state, and the
# address bar always CARRIES it, so the URL a reader copies is the view they
# are looking at. ?asset= stays per page (controls.register_asset_link); the
# three globals are handled here once because they are app state, not page
# state.

@app.callback(
    Output('global_week_store', 'data', allow_duplicate=True),
    Output('global_model_store', 'data', allow_duplicate=True),
    Output('global_lookback_store', 'data', allow_duplicate=True),
    Input('url', 'search'),
    State('global_lookback_store', 'data'),
    State('global_model_store', 'data'),
    # 'initial_duplicate', because the initial call is the whole point: a deep
    # link does its work on document load. Later fires are navbar navigations,
    # whose bare URLs deep_link_params answers with "leave everything alone".
    prevent_initial_call='initial_duplicate',
)
def apply_deep_link(search, stored_lookback, stored_model=None):
    """?date= / ?model= / ?lookback= into the global stores; see deep_link_params
    for what is honoured and why absence never resets anything.

    One exception to that: a stored lookback this request may not use (a session
    that logged out, or one from a local run) is reset to the default. Every reader
    already resolves it to 52, but left in the store the URL writer below would keep
    printing it in the address bar. The same holds for a stored model: a public
    request reads the default model, so a gated one is reset to it."""
    params = controls.deep_link_params(
        search, dates=get_indexer().get_available_dates())
    lookback = params.get('global_lookback_store', no_update)
    if (lookback is no_update and stored_lookback is not None
            and controls.canon_lookback(stored_lookback) != stored_lookback):
        lookback = controls.LOOKBACK_DEFAULT
    model = params.get('global_model_store', no_update)
    if (model is no_update and stored_model is not None
            and controls.gate_model(stored_model) != stored_model):
        model = models.DEFAULT_MODEL.key
    return (params.get('global_week_store', no_update), model, lookback)


# The write half. replaceState, not pushState: this is view state, and a
# history entry per control change would turn Back into an undo stack. Only
# NON-DEFAULT state is written, so an untouched session keeps clean URLs; and
# because it re-runs on every pathname change, a parked week or chosen model
# follows the reader across navbar navigation in the address bar itself, which
# is what makes any page shareable at any moment with plain copy-paste. Merging
# through URLSearchParams preserves page-owned params (?asset=, ?file=) on the
# page that set them, while navigation drops them naturally: the router pushes
# a bare pathname, and this only re-adds the three globals.
app.clientside_callback(
    f"""
    function(week, model, lookback, _pathname) {{
        const params = new URLSearchParams(window.location.search);
        const set = (k, v) => v ? params.set(k, v) : params.delete(k);
        set('date', week || '');
        set('model', (model && model !== '{models.DEFAULT_MODEL.key}') ? model : '');
        set('lookback', (lookback && lookback !== '{controls.LOOKBACK_DEFAULT}') ? lookback : '');
        const q = params.toString();
        const next = window.location.pathname + (q ? '?' + q : '');
        if (next !== window.location.pathname + window.location.search) {{
            history.replaceState(null, '', next);
        }}
        return window.dash_clientside.no_update;
    }}
    """,
    Output('url_sync_sink', 'data'),
    Input('global_week_store', 'data'),
    Input('global_model_store', 'data'),
    Input('global_lookback_store', 'data'),
    Input('url', 'pathname'),
)

# The dropdown pages' active state. NavLinks match the URL themselves via
# active="exact"; DropdownMenuItem only takes a boolean, so each item's id
# carries its href and this compares the lot against the path on every
# navigation. Clientside because it is a string comparison per menu entry.
app.clientside_callback(
    """
    function(pathname) {
        return dash_clientside.callback_context.outputs_list.map(
            o => o.id.href === pathname);
    }
    """,
    Output({'type': 'nav_dropdown_item', 'href': dash.ALL}, 'active'),
    Input('url', 'pathname'),
)

app.clientside_callback(
    report_view.MENU_JS,
    Output("report_view_menu", "label"),
    Output("report_view_latest", "active"),
    Output("report_view_weekly", "active"),
    Input("report_view_latest", "n_clicks"),
    Input("report_view_weekly", "n_clicks"),
    Input("url", "pathname"),
)


@app.callback(
    Output("navbar_timestamp_text", "children"),
    Output("cot_release_store", "data"),
    Input("navbar_update_interval", "n_intervals"),
    State("navbar_timestamp_text", "children"),
    State("cot_release_store", "data"),
)
def update_graphs_date(n, current_text, current_release):
    """Refresh the index if the store advanced, then show the CFTC release date.

    This is the app's data poller as well as its badge. The two jobs belong on one
    callback because they read the same signal: cotdata rewrites status.json once,
    atomically, at the end of a producer run, and both the badge below and
    refresh_if_stale key on its cot_legacy newest_data.

    They used to disagree, and visibly. The badge has always read status.json
    uncached, so it moved the moment a new week landed, while the only staleness
    check in the indexer sat inside get_symbols_data's lru_cache and therefore never
    ran on a warm board. On 2026-08-07 that gap was 4h40m of a navbar reading
    2026-08-04 above pages reading 2026-07-28.

    dcc.Interval is client-side, so this fires on every page load and then every 5
    minutes for as long as a tab stays open. With no tab open nothing polls, and the
    first load after a release pays the ~2 minute rebuild.

    It also republishes the week into cot_release_store, which is what lets a page
    already on screen notice. The badge alone was the narrower half of the same bug it
    was built to fix: it moved the moment a week landed while the page under it kept
    rendering the previous one, and on a tab nobody reloaded, that disagreement was
    permanent rather than a two minute window.

    The store is written only when the week CHANGES, so the five-minute tick does not
    wake every subscriber for nothing. A read that fails leaves both outputs alone:
    latest_update_timestamp returns None mid-sync (replication is not atomic), and
    replacing a real date with "unavailable" on a tab that was showing one would make
    the badge flicker on exactly the day it matters most.
    """
    get_indexer().refresh_if_stale()

    release = cotDatabase.latest_update_timestamp()
    if release is None:
        return (no_update if current_text else "CFTC Data Release: unavailable",
                no_update)

    # The text names the week the pages are built on, plus a newer mid-week report when
    # there is one. The store keeps the raw date, so an open page still redraws when a
    # mid-week report lands and picks up its marks.
    week = release_week.charted_week(release, get_indexer().get_available_dates())
    return (release_week.badge_text(release, week),
            no_update if release == current_release else release)



