"""Which COT reports a visitor is looking at: the latest, or the Friday reports only.

The CFTC publishes two reports a week since 2026-12-16. The site shows whatever was
published last (`cotmetrics.cadence.LATEST`): from Wednesday to Friday that is Monday's
positions, then Friday's report takes over. The menu under the site title switches to
the Friday reports only, the once-a-week series the models were tested on.

The two views differ in more than their newest row. On the latest view every 0-100
positioning index is scored against EVERY report inside its lookback, counted back in
calendar days, so a high or low that Monday's report set stays in the range after Friday's
report has taken its place as the week's row (cotmetrics 0.25.0, `cadence`). The Friday
view scores one report a week, as it always has. So a setup can differ between the two
views on a day when both end on the same report.

The choice is a cookie, read once per request and set as the cotmetrics cadence for
everything that request does, so no page, callback or helper passes it along and none
can forget to. Changing it reloads the page, for the same reason.

Not everything follows the visitor. The weekly email, the /weekly pages and the sitemap
are records of a Friday report and stay on those. Code outside a request (the poller, the
email) gets cotmetrics' own default, which is also the Friday reports.
"""
import cotmetrics.cadence as cadence
from flask import request

COOKIE = "cot_reports"
#: The only cookie value that means anything. Absent or unknown is the latest report.
FRIDAY = "friday"

#: (cadence, menu item, short name on the closed menu)
CHOICES = (
    (cadence.LATEST, "Latest report", "Latest"),
    (cadence.WEEKLY, "Friday reports only", "Friday only"),
)

#: Pages that are the record of a Friday report whoever opens them.
WEEKLY_PATHS = ("/weekly", "/sitemap.xml")


def cadence_for(path, cookie):
    """The cadence one request reads."""
    if any(path == p or path.startswith(p + "/") for p in WEEKLY_PATHS):
        return cadence.WEEKLY
    return cadence.WEEKLY if cookie == FRIDAY else cadence.LATEST


def install(server):
    """Set the cadence for every request, and clear it after: the thread is reused."""

    @server.before_request
    def set_cadence():
        cadence.set_current(cadence_for(request.path, request.cookies.get(COOKIE)))

    @server.teardown_request
    def clear_cadence(_error=None):
        cadence.set_current(None)


#: Browser side: read the cookie into the menu, and write it on a click. Clientside so
#: the menu is right on the first paint and a click costs no round trip before the reload.
MENU_JS = f"""
function(_latest, _friday, _path) {{
    const names = {{latest: "{CHOICES[0][2]}", weekly: "{CHOICES[1][2]}"}};
    const read = () => /(?:^|; )%(cookie)s=%(friday)s(?:;|$)/.test(document.cookie)
        ? "weekly" : "latest";
    const hit = (dash_clientside.callback_context.triggered || [])
        .find(t => t.value && t.prop_id.startsWith("report_view_"));
    if (hit) {{
        const want = hit.prop_id.startsWith("report_view_weekly") ? "weekly" : "latest";
        if (want !== read()) {{
            document.cookie = want === "weekly"
                ? "%(cookie)s=%(friday)s; path=/; max-age=31536000; samesite=lax"
                : "%(cookie)s=; path=/; max-age=0; samesite=lax";
            window.location.reload();
        }}
    }}
    const now = read();
    return [names[now], now === "latest", now === "weekly"];
}}
""" % {"cookie": COOKIE, "friday": FRIDAY}
