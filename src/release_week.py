"""Which report week the site is on, now that the CFTC publishes two a week.

From 2026-12-16 the store takes a Monday snapshot on Wednesdays and a Wednesday
snapshot on Fridays. cotdata's default read keeps the weekly series to the Friday
release (cotdata ADR-0004), so every index, board and email is built on that series,
while ``status.json`` names whichever report landed last. The two dates agree from
Friday to Wednesday and differ from Wednesday to Friday.

Anything that means "a new week exists" must therefore ask the index, not the store.
The weekly email used the store's date, which would have mailed last week's board a
second time on every mid-week release.
"""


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
