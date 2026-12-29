"""Mail the operator when the market internals page's data has stopped arriving.

The page draws two feeds: the ETF bars (the Windows box's 17:30 equities task) and the
TradingView breadth series (its two evening Claude routines, about 18:30 and 19:45). When
one stops, the page still publishes, with that feed's cards on the old session and only a
"trailing" line in the publish log. That is how 2026-12-28 went unnoticed: the Claude app's
sign-in on the box had expired, both routines were skipped, and the headwind count mixed
that day's prices with the breadth of the 24th.

Run at 20:30 New York time by server-side/publish-internals.cron, after the second routine.
A series is behind when its newest bar, provisional included, is older than the last market
session. Sessions come from macro_calendar.market_notes, so a holiday or a weekend is not a
fault. An unscheduled closure is not modelled and would mail once.

One email per missed session, recorded in internals_feed.json beside the subscriber DB
(INTERNALS_FEED_STATE overrides it). It is written only after a send that returned, so a
failed send is retried the next day. A weekend after a missed Friday stays quiet; a second
missed session mails again.

Without --send it only prints, so running it by hand on the Mac never mails anyone. From
.env it takes only the names in ENV_KEYS, by parsing rather than sourcing (the rule in
send_consensus_email.py). The environment wins over .env.

    PYTHONPATH=src .venv/bin/python scripts/check_internals_feed.py          # print only
    PYTHONPATH=src .venv/bin/python scripts/check_internals_feed.py --send   # cron
    PYTHONPATH=src .venv/bin/python scripts/check_internals_feed.py --test-email

--test-email mails a short test message now and touches no state.

Exit 0 when the feeds are current or the email went out, 1 when a feed is behind on a
print-only run or a send failed.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path
from zoneinfo import ZoneInfo

STATE_ENV = "INTERNALS_FEED_STATE"
ENV_KEYS = ("EMAIL_USER", "RECEIVER_EMAIL_USER", "EMAIL_PASSWORD", STATE_ENV,
            "COT_SUBSCRIBERS_DB", "COTMETRICS_DB", "COTDATA_STORE", "MARKETDATA_STORE")
#: From this hour (New York) today's session is due; before it, the previous one is.
DUE_HOUR = 20
PRICES, BREADTH = "prices", "breadth"
FIXES = {
    BREADTH: ("The breadth series come from two Claude routines on the Windows box "
              "(series-routine and series-routine-backup). Open the Claude app there and check "
              "that it is signed in: an expired sign-in skips both without a word. Then run "
              "series-routine-backup with Run now."),
    PRICES: ("The ETF prices come from the 'marketdata equities' task on the Windows box "
             "(weekdays 17:30). Check that the box is on, that the task ran, and that its sync "
             "reached this server."),
}


def last_session(now: datetime) -> date:
    """The newest US stock session whose data is due at `now` (New York time)."""
    from components.macro_calendar import market_notes
    day = now.date() if now.hour >= DUE_HOUR else now.date() - timedelta(days=1)
    while day.weekday() > 4 or market_notes(day.year).get(day, (False, ""))[0]:
        day -= timedelta(days=1)
    return day


def feeds():
    """{feed: symbols} for what the page reads."""
    from components import market_internals as mi
    breadth = [mi.FOMO_SYMBOL]
    for _, hi, lo in mi.NET_HIGHS_SYMBOLS:
        breadth += [hi, lo]
    for pair in mi.ISSUES_SYMBOLS.values():
        breadth += pair
    return {PRICES: ("QQQ", "SPY", mi.CREDIT_SYMBOL), BREADTH: tuple(breadth)}


def newest(symbol, get_bars):
    """The date of the symbol's newest bar, its provisional sibling's included, or None."""
    from components.market_internals import PROVISIONAL_SUFFIX
    found = []
    for name in (symbol, symbol + PROVISIONAL_SUFFIX):
        try:
            frame = get_bars(name)
        except Exception:  # noqa: BLE001 -- an ETF has no sibling; a lost series reads as None
            continue
        if frame is not None and not frame.empty:
            found.append(frame.index.max().date())
    return max(found, default=None)


def behind(session, get_bars, symbols_by_feed=None):
    """{feed: {symbol: newest date or None}} for the symbols older than `session`."""
    out = {}
    for feed, symbols in (symbols_by_feed or feeds()).items():
        late = {s: d for s in symbols
                if (d := newest(s, get_bars)) is None or d < session}
        if late:
            out[feed] = late
    return out


def compose(session, late):
    """(subject, body) of the alert."""
    subject = f"Market internals: {' and '.join(late)} data missing for {session:%b %-d}"
    lines = [f"The market internals page is missing data for {session:%A, %B %-d, %Y}.", ""]
    for feed, symbols in late.items():
        lines.append(f"{feed.capitalize()}, newest bar held:")
        lines += [f"  {s}: {d if d else 'nothing in the store'}" for s, d in symbols.items()]
        lines += ["", FIXES[feed], ""]
    lines += ["Until then the page mixes dates, so do not rely on its headwind count.", "",
              "After a fix, publish without waiting for the next evening run:",
              "  publish.sh internals"]
    return subject, "\n".join(lines) + "\n"


def mail(subject, body, env, smtp_factory=None):
    """Send to the operator address only."""
    from cotmetrics.weekly_email import email_config

    import subscribers
    sender, receiver, password = email_config(env)
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, sender, receiver
    server = subscribers._smtp(env, smtp_factory)
    try:
        server.login(sender, password)
        server.sendmail(sender, receiver, msg.as_string())
    finally:
        server.quit()


def state_path(env):
    if env.get(STATE_ENV):
        return Path(env[STATE_ENV])
    import subscribers
    return subscribers.db_path(env).parent / "internals_feed.json"


def check(env, now, get_bars, send=False, mailer=mail, symbols_by_feed=None):
    """Look, and mail when asked to. Returns 'current', 'behind' (print only),
    'already-sent', 'sent' or 'failed'."""
    import weekly_email_trigger as ledger
    session = last_session(now)
    late = behind(session, get_bars, symbols_by_feed)
    if not late:
        return "current"
    subject, body = compose(session, late)
    print(f"check_internals_feed: {subject}", file=sys.stderr)
    if not send:
        print(body)
        return "behind"
    path = state_path(env)
    if (ledger.read_last_sent(path) or "") >= session.isoformat():
        return "already-sent"
    try:
        mailer(subject, body, env)
    except Exception as e:  # noqa: BLE001
        print(f"check_internals_feed: send failed, will retry next run: {e}", file=sys.stderr)
        return "failed"
    ledger.write_last_sent(path, session.isoformat())
    return "sent"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", default=None, help="default: the checkout's .env")
    ap.add_argument("--send", action="store_true", help="mail the operator when behind")
    ap.add_argument("--test-email", action="store_true", help="mail a test message now")
    args = ap.parse_args(argv)

    repo = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo / "scripts"))
    from send_consensus_email import read_env_file
    env = {**read_env_file(args.env_file or repo / ".env", ENV_KEYS), **os.environ}
    # cotmetrics and marketdata read their stores from the process environment.
    for key in ENV_KEYS:
        if key in env:
            os.environ.setdefault(key, env[key])

    if args.test_email:
        mail("Market internals: test alert",
             "This is a test of the missing-data alert. Nothing is wrong.\n", env)
        print("check_internals_feed: test email sent")
        return 0

    import marketdata
    now = datetime.now(ZoneInfo("America/New_York"))
    result = check(env, now, marketdata.get_bars, send=args.send)
    print(f"check_internals_feed: {now:%Y-%m-%d %H:%M} {result}")
    return 1 if result in ("behind", "failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
