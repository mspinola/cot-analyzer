"""Which URLs this app actually serves, and what to say about the ones it does not.

Split out of `app_cot` for the reason `main.py` splits `price_store_verdict` out of
`check_price_store`: the I/O half (read the request, consult the live page registry,
return a response) is uninteresting, and the arguable half is the membership test. This
module is the arguable half, pure and importable without instantiating a Dash app.

The problem it solves: `use_pages=True` registers a catch-all `/<path:path>` that serves
the Dash index for ANY url, leaving the "page not found" screen to the client-side
router. The status code is therefore 200 no matter what was asked for. Vulnerability
scanners probing for `/shell.php`, `/wp-is.php` and a few hundred similar each received
a 200 and a full app shell, which costs bandwidth, makes the visit log unable to
separate a page view from a probe, and advertises the host as a live PHP target.
"""

import re

#: Prefixes under which Dash serves generated or static content. Everything below them
#: is Dash's to answer for, including its own errors, so membership stops here rather
#: than trying to enumerate fingerprinted asset filenames. The one carve-out is vendor
#: source maps, which Dash answers for badly; see `is_vendor_sourcemap`.
SERVED_PREFIXES = (
    '/_dash-component-suites/',
    '/assets/',
    '/static/',
)

#: The view beacon: a one-pixel image a page served from ANOTHER origin loads so
#: its views land in the same visitor log as this app's pages. The first such
#: page is the DBMF dashboard, a static GitHub Pages site under the same domain
#: (dbmf.bluemagicai.com) with no server of its own, so nothing on that side can
#: run `record_visit`. The name is deliberately bland: the common blocklists
#: match /beacon, /track, /pixel.gif and /collect, and a request they drop is a
#: view never counted. Named in EXTRA_PATHS below so the unknown-path guard
#: admits it.
BEACON_PATH = '/seen.gif'

#: Where Market Internals lives since it left this app (docs/internals-publishing.md).
#: /internals 301s here, and the Monitors menu links it.
INTERNALS_URL = 'https://internals.bluemagicai.com/'

#: Where the consensus snapshot is published (docs/consensus-publishing.md). /consensus
#: on this app 301s there, so the short address works.
CONSENSUS_URL = 'https://consensus.bluemagicai.com/'

#: The consensus email's signup page (subscribers.LIST_CONSENSUS). It lives on this app
#: because the consensus site is static Pages and cannot take a form post; every
#: consensus page links here.
CONSENSUS_SUBSCRIBE_PATH = '/subscribe/consensus'

#: Real paths belonging to no page: the browser's automatic favicon request, Dash's
#: own copy of it, the email-link and crawler endpoints (plain Flask routes in
#: app_cot, which `app.routes` does not list because it only knows Dash's own),
#: and the two old addresses that are explicit 301 routes, invisible to
#: `app.routes` the same way: /graphs to /analysis?view=grid, and /crowd to /
#: since the Crowdedness Board became the landing page, and /internals to its
#: own subdomain (INTERNALS_URL above). A redirect's own path
#: has to be admitted HERE or this guard 404s it before the route ever runs,
#: which turns a working redirect into a dead bookmark.
EXTRA_PATHS = frozenset({'/favicon.ico', '/_favicon.ico',
                         '/confirm', '/unsubscribe', CONSENSUS_SUBSCRIBE_PATH, '/graphs', '/crowd', '/internals', '/consensus',
                         '/robots.txt', '/sitemap.xml',
                         '/manifest.webmanifest', '/sw.js',
                         BEACON_PATH})

#: Which external pages the beacon will log, keyed by the `p` query value the
#: page sends, valued by the path recorded for it. An ALLOWLIST, not a
#: passthrough: the query string is anyone's to write, and the visitor log must
#: never carry a string a stranger chose. An unlisted key is answered with the
#: pixel and logged as nothing.
#:
#: All are pages of the dbmf-tracker publisher (dbmf., orr., ahlt. and, from
#: 2026-11-22, allw.bluemagicai.com, with /orr and /ahlt also still beside the first, and
#: sentiment.bluemagicai.com, this app's sentiment page rendered static by
#: scripts/export_sentiment_page.py and pushed by the same publisher). That
#: publisher derives both the beacon key and the GoatCounter path from one name
#: (the file name of an extra, `--key` for a page at its own domain), so a page is
#: already sending `p=<name>` the day it goes up; this side is the half that
#: decides what gets logged, so a key must be listed here BEFORE the publisher
#: starts sending it, or the views in between are answered and dropped. Nothing
#: breaks either way, which is exactly why the ordering is easy to get wrong and
#: worth saying: /ahlt was published and counted as nothing until it was listed.
#:
#: `internals` goes up through the same publisher: the market internals page's static copy
#: (scripts/export_internals_page.py, docs/internals-publishing.md). Its recorded path
#: is the old app page's own, on purpose: `/internals` now redirects to the static
#: copy, so one path carries the page's views across the move.
#:
#: `etf` (etf.bluemagicai.com, from 2026-12-02) is the one page here built outside this
#: app and dbmf-tracker: the two public tabs of npf's ETF flows report, pushed from the
#: Mac by npf's scripts/etf_flows_publish.sh through the same publisher.
EXTERNAL_PAGES = {'dbmf': '/dbmf', 'orr': '/orr', 'ahlt': '/ahlt', 'surveys': '/surveys',
                  'internals': '/internals', 'allw': '/allw', 'kmlm': '/kmlm',
                  'trend': '/trend', 'etf': '/etf', 'roundhill': '/roundhill',
                  'consensus': '/consensus', 'year-2026': '/year-2026'}

#: A 1x1 transparent GIF, 43 bytes. Answering with a real image rather than a
#: 204 keeps a plain <img> beacon from logging a broken-image error in the
#: visitor's console; pinned by test_visit_capture through PIL.
PIXEL_GIF = (b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff'
             b'!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00'
             b'\x00\x02\x02D\x01\x00;')


def external_page_path(key):
    """The path the visitor log records for an external page's beacon, or None."""
    return EXTERNAL_PAGES.get(key or '')


#: Operator surfaces and internal viewers: out of the sitemap, disallowed in
#: robots.txt. A search result should never land a visitor on the admin login
#: or a raw parquet browser.
#: The login-gated NPF pages (phase 2 of docs/design/2026-11-21-public-lookbacks-npf-
#: behind-login.md). A crawler gets their sign-in note, so they are not indexed.
#: /setups left this set 2026-11-21: it is public on 26/52 and the default model.
PRIVATE_PATHS = frozenset({'/scorecard', '/divergence'})

NOINDEX_PATHS = frozenset({'/admin', '/raw_data', '/citpy', '/citpy/view', '/news-failure'}) | PRIVATE_PATHS

#: The weekly report pages: /weekly and /weekly/<date>. The one dynamic family
#: this guard admits, and only in date SHAPE: whether a well-formed week is
#: actually published is the route handler's question (it 404s the rest), while
#: /weekly/anything-else must never fall through to the Dash catch-all and come
#: back as a 200 app shell.
WEEKLY_RE = re.compile(r'^/weekly(/\d{4}-\d{2}-\d{2})?$')

#: The private timeline dashboard (`timeline_site`): the page and its data files,
#: in file-name SHAPE only. The route itself decides whether this request may
#: see them, and answers the themed 404 when not, so admitting the shape here
#: reveals nothing. Deliberately not in NOINDEX_PATHS: robots.txt would name it.
TIMELINE_RE = re.compile(r'^/timeline(/data/[a-z][a-z_]*\.(csv|json))?$')

#: The private weekly watchlist (`watchlist_site`): the same arrangement and the same
#: reasoning, with its own file shapes (the week index, one file per COT report date).
WATCHLIST_RE = re.compile(r'^/watchlist(/data/(index|week_\d{4}-\d{2}-\d{2})\.json)?$')


def robots_txt(base_url):
    """The crawl policy: everything public, the operator surfaces excluded, and
    the sitemap named (which is how most engines find it)."""
    lines = ["User-agent: *"]
    lines += [f"Disallow: {path}" for path in sorted(NOINDEX_PATHS)]
    lines += ["", f"Sitemap: {base_url}/sitemap.xml", ""]
    return "\n".join(lines)


def sitemap_xml(base_url, page_paths, lastmod=None, extra=()):
    """Every public page as a sitemap entry, plus any (path, lastmod) extras.

    Built from the live page registry rather than a hand-kept list, so a new
    page is discoverable the day it ships; NOINDEX_PATHS is the only curation.
    `lastmod` is the newest COT week when the caller has one: the data pages
    genuinely change once per release, and telling crawlers when invites a
    weekly re-crawl. `extra` carries the weekly report pages, each dated with
    its own week rather than the shared lastmod.
    """
    def entry(loc, mod):
        text = f"  <url>\n    <loc>{loc}</loc>"
        if mod:
            text += f"\n    <lastmod>{mod}</lastmod>"
        return text + "\n  </url>"

    urls = [entry(f"{base_url}{path}", lastmod)
            for path in sorted({_normalize(p) for p in page_paths if p}
                               - NOINDEX_PATHS)]
    urls += [entry(f"{base_url}{path}", mod) for path, mod in extra]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(urls) + "\n</urlset>\n")


def _normalize(path: str) -> str:
    """Collapse the trailing-slash spelling, so `/exposure/` matches `/exposure`.

    Dash's client-side router treats the two as one page, so the guard must too, or a
    url a person can reach by typing it with a slash 404s while the same page loads
    without one.
    """
    return path.rstrip('/') or '/'


def is_known_path(path: str, page_paths, dash_routes) -> bool:
    """Is `path` served by a registered page or a Dash route?

    `page_paths` and `dash_routes` are passed in rather than read from globals so this
    stays a pure membership test. The caller supplies them from `dash.page_registry` and
    `app.routes` at REQUEST time, not import time: reading the same live objects the
    client-side router resolves against is what keeps this guard from ever disagreeing
    with the page that would have rendered.
    """
    if path.startswith(SERVED_PREFIXES):
        return True
    normalized = _normalize(path)
    if normalized in EXTRA_PATHS:
        return True
    if WEEKLY_RE.match(normalized):
        return True
    if TIMELINE_RE.match(path) or WATCHLIST_RE.match(path):
        return True
    if normalized in {_normalize(route) for route in dash_routes}:
        return True
    return normalized in {_normalize(p) for p in page_paths if p}


def is_vendor_sourcemap(path: str) -> bool:
    """Is `path` a devtools request for a source map of a Dash vendor bundle?

    Any browser with devtools open asks for these by appending `.map` to every
    fingerprinted bundle url it loaded. Dash cannot answer them cleanly: for maps it
    never registered (all of `deps/`, dash-bootstrap-components) `serve_component_suites`
    raises `DependencyException`, and a registered map missing from the installed wheel
    (`dash_renderer.min.js.map`) fails the package read instead. Either way the reply is
    a 500 with a full traceback in the server log, one per bundle per devtools session.

    So the app declines ALL vendor maps with a quiet 404 rather than replicating Dash's
    fingerprint parsing to predict which few would succeed. The cost is that devtools
    cannot pretty-print minified vendor bundles; the app's own scripts live under
    `/assets/` and are unaffected.
    """
    return path.startswith('/_dash-component-suites/') and path.endswith('.map')


def not_found_page(background: str, text: str, bright: str) -> str:
    """The 404 body: themed, navigable, and deliberately not the Dash shell.

    A 404 should not cost a full app payload, and a scanner should not be handed one.
    The other reader who arrives here is a person who mistyped a url, which is why it
    is styled and carries a way back rather than being a bare status line.
    """
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>404 - Not found | COT Analyzer</title>
<style>
  body {{ background:{background}; color:{text};
         font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
         display:flex; align-items:center; justify-content:center;
         height:100vh; margin:0; text-align:center; }}
  h1 {{ color:{bright}; font-size:1.5rem; margin:0 0 .5rem; }}
  p  {{ margin:0 0 1rem; font-size:.9rem; }}
  a  {{ color:{bright}; }}
</style></head>
<body><div>
  <h1>404 &mdash; not found</h1>
  <p>No page is served at this address.</p>
  <a href="/">Back to COT Analyzer</a>
</div></body></html>"""


def message_page(title: str, body: str,
                 background: str, text: str, bright: str) -> str:
    """A one-sentence themed page, for the email-link endpoints.

    Same argument as `not_found_page`: /confirm and /unsubscribe are clicked from
    an email, and their whole answer is one sentence, so serving the Dash shell
    to say it would cost a full app payload to a reader who wants a receipt.
    """
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} | COT Analyzer</title>
<style>
  body {{ background:{background}; color:{text};
         font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
         display:flex; align-items:center; justify-content:center;
         height:100vh; margin:0; text-align:center; }}
  h1 {{ color:{bright}; font-size:1.5rem; margin:0 0 .5rem; }}
  p  {{ margin:0 0 1rem; font-size:.9rem; }}
  a  {{ color:{bright}; }}
</style></head>
<body><div>
  <h1>{title}</h1>
  <p>{body}</p>
  <a href="/">Back to COT Analyzer</a>
</div></body></html>"""


def consensus_subscribe_page(background: str, text: str, bright: str,
                             message: str = "") -> str:
    """The consensus email's signup form: one address box, one button.

    A plain HTML form posting to itself, not a Dash page, for the same reason as
    `message_page`: a visitor arriving from the static consensus site wants one box,
    not the app shell. `message` is the result line after a submit, already plain
    text (escaped here). The hidden `website` box is a honeypot: people never see it,
    form-filling bots fill it, and a filled one is answered as a success and ignored.
    """
    import html as _html
    note = (f'<p class="msg" role="status">{_html.escape(message)}</p>' if message else "")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Consensus snapshot by email</title>
<style>
  body {{ background:{background}; color:{text};
         font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
         display:flex; align-items:center; justify-content:center;
         min-height:100vh; margin:0; padding:0 16px; }}
  main {{ max-width:440px; }}
  h1 {{ color:{bright}; font-size:1.4rem; margin:0 0 .5rem; }}
  p  {{ margin:0 0 1rem; font-size:.92rem; line-height:1.5; }}
  form {{ display:flex; gap:8px; margin:0 0 1rem; }}
  input[type=email] {{ flex:1; min-width:0; padding:9px 10px; font:inherit; border-radius:6px;
         border:1px solid #444; background:#151a1e; color:{bright}; }}
  button {{ padding:9px 16px; font:inherit; font-weight:600; border:0; border-radius:6px;
         background:#268bd2; color:#fff; cursor:pointer; }}
  .hp {{ position:absolute; left:-9999px; }}
  .msg {{ color:{bright}; }}
  a  {{ color:{bright}; }}
</style></head>
<body><main>
  <h1>Get the Consensus snapshot by email</h1>
  <p>One email each Sunday when the new snapshot is published: the bottom line, the
  call on each asset, what is driving the story and a link to the full page. A
  confirmation link comes first, and every email carries an unsubscribe link.</p>
  {note}
  <form method="post" action="{CONSENSUS_SUBSCRIBE_PATH}">
    <label class="hp">Website <input name="website" tabindex="-1" autocomplete="off"></label>
    <input type="email" name="email" required placeholder="you@example.com"
           aria-label="Email address" autocomplete="email">
    <button type="submit">Subscribe</button>
  </form>
  <p><a href="{CONSENSUS_URL}">Back to the Consensus snapshot</a></p>
</main></body></html>"""


def cache_policy(path, fingerprinted, content_type):
    """The Cache-Control one response should carry, or None to leave it alone.

    Lives here beside the other request-boundary policy (`is_known_path`) so it
    is testable without building the Dash app. Nginx passes origin headers
    through untouched, so this IS the edge's behaviour. Measured at the origin
    before it existed:

    * Component suites already shipped `max-age=31536000` on version-and-build
      fingerprinted URLs (Dash's own doing). `immutable` is added so a refresh
      does not revalidate a year-cached bundle, and the policy is stated here
      rather than trusted to stay Dash's default.
    * `/assets/` files shipped `no-cache` plus an ETag, so every page load spent
      a conditional round trip per file. Dash fingerprints their URLs with
      `?m=<mtime>`, which changes when the file does, so WITH the fingerprint
      they are safe to cache for a year; a bare un-fingerprinted fetch keeps
      Dash's revalidation, because that URL never changes.
    * The dash endpoints and the documents shipped no Cache-Control at all,
      which invites heuristic caching: a heuristically cached /_dash-layout is
      how a stale layout could serve. `no-store` for the endpoints; `no-cache`
      for the HTML shell, which is small and whose script URLs carry the
      fingerprints doing the real caching.
    """
    if path.startswith('/_dash-component-suites/'):
        return 'public, max-age=31536000, immutable'
    if path.startswith('/assets/'):
        return 'public, max-age=31536000, immutable' if fingerprinted else None
    if path.startswith(('/_dash-layout', '/_dash-dependencies',
                        '/_dash-update-component')):
        return 'no-store'
    # The install surface revalidates: a service worker or manifest cached
    # long would pin every installed app to an old worker (browsers cap a
    # worker script's HTTP cache at a day, but explicit beats capped).
    if path in ('/manifest.webmanifest', '/sw.js'):
        return 'no-cache'
    # The view beacon counts document loads, so a cached pixel is a view that
    # never reached the log. `no-store`, not `no-cache`: a revalidation is a
    # request too, but one the browser may answer from its own copy on a
    # back/forward navigation without asking.
    if path == BEACON_PATH:
        return 'no-store'
    # A DATED weekly report barely changes once its week has passed (a store
    # revision or a copy tweak, both rare), and its cold render is the most
    # expensive page this app serves, so a day of public caching is cheap
    # honesty. The /weekly index is excluded: it gains a row per release and
    # must not read stale on a Friday.
    # The private timeline and watchlist (page and data) are never stored by anyone:
    # they are served per login, and a shared cache must not hand one to the next caller.
    if TIMELINE_RE.match(path) or WATCHLIST_RE.match(path):
        return 'private, no-store'
    if WEEKLY_RE.match(path) and path != '/weekly':
        return 'public, max-age=86400'
    if content_type.startswith('text/html'):
        return 'no-cache'
    return None
