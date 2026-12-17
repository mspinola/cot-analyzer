"""Which report week the site is on, now that the CFTC publishes two a week.

From 2026-12-16 the store takes a Monday snapshot on Wednesdays and a Wednesday
snapshot on Fridays. The weekly series keeps to the Friday release (cotdata ADR-0004),
and the weekly email and the Friday-reports view (`report_view`) are built on it, while
``status.json`` names whichever report landed last. The two dates agree from Friday to
Wednesday and differ from Wednesday to Friday. The default view follows the newest
report, so there the two always agree.

Anything that means "a new week exists" must therefore ask the index, not the store.
The weekly email used the store's date, which would have mailed last week's board a
second time on every mid-week release.
"""
from datetime import datetime


def charted_week(store_date, dates):
    """The newest week the pages are built on, as ``YYYY-MM-DD``, or None.

    ``dates`` is the index's own list, newest first (``get_available_dates``).

    ``store_date`` is what status.json said. None there is "no answer" (a replica read
    mid-sync), and stays no answer: the index would still name a week, but a caller
    told "no answer" stands down, which is what a half-delivered store deserves.
    """
    if store_date is None or not dates:
        return None
    return dates[0]


def badge_text(store_date, week):
    """The navbar line: the week the pages show, and a newer mid-week report if any."""
    if week and store_date > week:
        return f"CFTC Data Release: {week} (mid-week {store_date})"
    return f"CFTC Data Release: {store_date}"


def pretty_day(report_date, unknown="an unknown date"):
    """A report date in words with its weekday: "Wednesday December 16, 2026".

    The weekday is read from the date, never written into a caption. A weekly report
    described a Tuesday until 2026-12-08 and describes a Wednesday since, the Target
    Date control can pick either, and a few holiday weeks were always Mondays.
    """
    try:
        return datetime.strptime(report_date, "%Y-%m-%d").strftime("%A %B %d, %Y")
    except (TypeError, ValueError):
        return unknown
