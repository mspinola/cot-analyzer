"""The missing-data alert for the internals page: which session is due, which feeds are
behind it, and one email per missed session. Stub bars and a stub SMTP; no network."""
import importlib.util
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_internals_feed.py"
_spec = importlib.util.spec_from_file_location("check_internals_feed", _SCRIPT)
cif = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cif)

FEEDS = {cif.PRICES: ("QQQ",), cif.BREADTH: ("NYSE_NH52W",)}
MON = datetime(2026, 12, 28, 20, 30)


def bars(**last):
    """A get_bars whose symbols end on the given days; anything else raises."""
    def get_bars(symbol):
        return pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex([last[symbol]]))
    return get_bars


# The night this was written for: prices in, breadth stopped at the 24th.
STUCK = bars(QQQ="2026-12-28", NYSE_NH52W="2026-12-23", NYSE_NH52W_PROVISIONAL="2026-12-24")
GOOD = bars(QQQ="2026-12-28", NYSE_NH52W="2026-12-24", NYSE_NH52W_PROVISIONAL="2026-12-28")


@pytest.mark.parametrize("now, due", [
    (MON, date(2026, 12, 28)),
    (datetime(2026, 12, 28, 9, 0), date(2026, 12, 24)),    # morning: Friday was Christmas
    (datetime(2026, 12, 25, 20, 30), date(2026, 12, 24)),  # the holiday itself
    (datetime(2026, 12, 27, 20, 30), date(2026, 12, 24)),  # the Sunday after it
    (datetime(2027, 1, 1, 20, 30), date(2026, 12, 31)),    # over the year end
])
def test_the_due_session_skips_weekends_and_holidays(now, due):
    assert cif.last_session(now) == due


def test_a_provisional_bar_counts_as_delivered():
    assert cif.behind(date(2026, 12, 28), GOOD, FEEDS) == {}


def test_only_the_stopped_feed_is_named():
    late = cif.behind(date(2026, 12, 28), STUCK, FEEDS)
    assert late == {cif.BREADTH: {"NYSE_NH52W": date(2026, 12, 24)}}
    subject, body = cif.compose(date(2026, 12, 28), late)
    assert subject == "Market internals: breadth data missing for Dec 28"
    assert "NYSE_NH52W: 2026-12-24" in body and "signed in" in body
    assert cif.FIXES[cif.PRICES] not in body


def test_a_series_the_store_lost_is_behind():
    late = cif.behind(date(2026, 12, 28), bars(QQQ="2026-12-28"), FEEDS)
    assert late == {cif.BREADTH: {"NYSE_NH52W": None}}


def test_the_real_symbol_list_covers_both_exchanges():
    got = cif.feeds()
    assert {"NASDAQ_FOMO_5D", "NASDAQ_NH52W", "NYSE_NL52W", "NYSE_ADV",
            "NASDAQ_DEC"} <= set(got[cif.BREADTH])


def run(tmp_path, get_bars, now=MON, **kw):
    sent = []
    kw.setdefault("mailer", lambda subject, body, env: sent.append(subject))
    env = {cif.STATE_ENV: str(tmp_path / "feed.json")}
    return cif.check(env, now, get_bars, symbols_by_feed=FEEDS, **kw), sent


def test_print_only_never_mails(tmp_path):
    assert run(tmp_path, STUCK) == ("behind", [])


def test_current_feeds_mail_nothing(tmp_path):
    assert run(tmp_path, GOOD, send=True) == ("current", [])


def test_one_email_per_missed_session(tmp_path):
    result, sent = run(tmp_path, STUCK, send=True)
    assert result == "sent" and len(sent) == 1
    assert run(tmp_path, STUCK, send=True) == ("already-sent", [])
    result, sent = run(tmp_path, STUCK, now=datetime(2026, 12, 29, 20, 30), send=True)
    assert result == "sent" and "Dec 29" in sent[0]


def test_a_failed_send_is_retried(tmp_path):
    def broken(subject, body, env):
        raise OSError("no route")
    assert run(tmp_path, STUCK, send=True, mailer=broken)[0] == "failed"
    assert run(tmp_path, STUCK, send=True)[0] == "sent"


def test_the_email_goes_to_the_operator_only():
    calls = []

    class Server:
        def login(self, *a): calls.append(("login", a))
        def sendmail(self, *a): calls.append(("sendmail", a))
        def quit(self): calls.append(("quit", ()))

    env = {"EMAIL_USER": "a@example.com", "RECEIVER_EMAIL_USER": "b@example.com",
           "EMAIL_PASSWORD": "x"}
    cif.mail("s", "b", env, smtp_factory=Server)
    assert [c[0] for c in calls] == ["login", "sendmail", "quit"]
    assert calls[1][1][:2] == ("a@example.com", "b@example.com")
