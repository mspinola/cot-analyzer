"""Weekly-email subscribers: the store, the tokens, and the fan-out send.

The weekly email (the Signal Matrix until 2026-10-29, the Crowdedness Board since;
see crowd_email) had exactly one recipient (RECEIVER_EMAIL_USER, the operator) and
no way for a site visitor to ask for it. This module is the whole
subscription feature except its two request surfaces: the About page renders the
form (components.subscribe) and app_cot serves the /confirm and /unsubscribe links.

Design decisions, each argued where it is implemented:

* **Double opt-in.** A public form that mails whatever address is typed into it is
  a harassment tool: anyone could sign up a victim. Nothing is sent weekly until
  the address's owner clicks a confirmation link that only their inbox received.
* **SQLite beside the weekly-email ledger**, not in cotmetrics' DB. Who subscribed
  to this deployment's email is deployment state, the same kind as which week was
  last sent; putting it in the shared cotmetrics DB would make a data-layer package
  the owner of a website's mailing list.
* **Tokens are capability URLs.** Confirm and unsubscribe are GET links in emails,
  so the token in the URL is the whole authentication. It is random (not derived
  from the email), never expires, and is stable across re-subscribes so the
  unsubscribe link in an old email keeps working.
* **The weekly fan-out sends the operator's exact edition** (one crowd_email.Edition,
  built once per send) with each subscriber's own unsubscribe link inside the body,
  in the text part, and as a List-Unsubscribe header. It used to append the link as
  a separate trailing HTML part, which kept the footer out of cotmetrics' shared
  build_message; now that the message is built here, the link can sit where a text
  reader and every client actually show it.
"""
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from datetime import datetime
from email.mime.text import MIMEText
from pathlib import Path

import cotmetrics.utils as utils

#: Overrides for tests and unusual deployments. The DB defaults beside the
#: weekly-email ledger in the XDG data dir (see weekly_email_trigger.state_path for
#: why the *data* dir: an OS purge of ~/.cache must not erase a mailing list).
DB_ENV = "COT_SUBSCRIBERS_DB"

#: Where the links in emails point. The confirm and unsubscribe URLs are built by a
#: background thread with no request in sight, so the public origin cannot be read
#: off a request and must be stated.
BASE_URL_ENV = "COT_PUBLIC_BASE_URL"
DEFAULT_BASE_URL = "https://bluemagicai.com"

#: Deliberately loose: one @, no spaces, a dot somewhere after it. Real validation
#: is the confirmation email itself; a regex that rejects a deliverable address is
#: a worse failure than one that accepts a bouncing one.
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

#: The form's abuse valve: attempts per client address per window. Three is enough
#: for a typo and two corrections; the fourth is a script.
RATE_LIMIT = 3
RATE_WINDOW_SECONDS = 3600

_attempts = {}
_attempts_lock = threading.Lock()

#: The mailing lists, by name, and the table each lives in. "cot" is the weekly
#: Crowdedness Board this module was written for; "consensus" (since 2026-12-21) is
#: the weekly consensus snapshot (consensus_email). One table per list rather than a
#: list column: the cot table's primary key is the address, every existing row and
#: token must keep working untouched, and an address on both lists is two
#: independent subscriptions with two tokens, so unsubscribing from one never
#: touches the other. Table names come only from this dict, never from a request.
LIST_COT = "cot"
LIST_CONSENSUS = "consensus"
LISTS = {LIST_COT: "subscribers", LIST_CONSENSUS: "consensus_subscribers"}

#: What each list's confirmation email and confirm page call the email.
LIST_TITLES = {
    LIST_COT: "the weekly COT Crowdedness Board from COT Analyzer",
    LIST_CONSENSUS: "the weekly Consensus snapshot from consensus.bluemagicai.com",
}
LIST_WHEN = {
    LIST_COT: "each week when the new CFTC report lands",
    LIST_CONSENSUS: "each Sunday when the new consensus snapshot is published",
}


def table_for(list_name):
    """The table for a list name; ValueError for anything not in LISTS."""
    try:
        return LISTS[list_name or LIST_COT]
    except KeyError:
        raise ValueError(f"unknown mailing list {list_name!r}") from None


def db_path(env=None):
    env = os.environ if env is None else env
    override = env.get(DB_ENV)
    if override:
        return Path(override)

    import cotmetrics.constants as const
    return Path(const.DB_PATH).parent / "subscribers.db"


def base_url(env=None):
    env = os.environ if env is None else env
    return (env.get(BASE_URL_ENV) or DEFAULT_BASE_URL).rstrip('/')


def _connect(env=None):
    path = db_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    for table in LISTS.values():
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {table} (
                email TEXT PRIMARY KEY,
                token TEXT NOT NULL UNIQUE,
                subscribed_at TEXT NOT NULL,
                confirmed_at TEXT,
                unsubscribed_at TEXT
            )
        """)
    return conn


def _now():
    return datetime.now().isoformat(timespec="seconds")


def normalize_email(raw):
    """The stored spelling, or None for anything that is not an address.

    Lowercased whole, not just the domain: the local part is case-sensitive by RFC
    and case-insensitive at every provider anyone subscribes from, and a table
    where Foo@ and foo@ are two rows double-mails that person.
    """
    email = (raw or "").strip().lower()
    if not email or len(email) > 254 or not EMAIL_RE.match(email):
        return None
    return email


def allow_attempt(ip, now=None):
    """One form submission's rate check. True means proceed.

    In-memory on purpose: the limit exists to blunt a scripted loop, not to
    survive a restart, and a table of request timestamps would be the only thing
    in the subscribers DB that is not about a subscriber.
    """
    now = time.time() if now is None else now
    with _attempts_lock:
        stamps = [t for t in _attempts.get(ip, []) if now - t < RATE_WINDOW_SECONDS]
        if len(stamps) >= RATE_LIMIT:
            _attempts[ip] = stamps
            return False
        stamps.append(now)
        _attempts[ip] = stamps
        return True


def subscribe(raw_email, env=None, list_name=LIST_COT):
    """Record intent to subscribe. Returns ('invalid'|'confirmed'|'pending', token).

    'confirmed' sends nothing: the form must not be usable to bombard an address
    that already gets the email. 'pending' covers a new address, a re-submitted
    unconfirmed one, and a previously unsubscribed one (which must re-confirm:
    an unsubscribe followed months later by a form submission is not proof the
    same person is behind both). The token is stable across all of it.
    """
    table = table_for(list_name)
    email = normalize_email(raw_email)
    if email is None:
        return "invalid", None

    conn = _connect(env)
    try:
        row = conn.execute(
            f"SELECT token, confirmed_at, unsubscribed_at FROM {table} "
            "WHERE email = ?", (email,)).fetchone()
        if row is None:
            token = secrets.token_urlsafe(24)
            conn.execute(
                f"INSERT INTO {table} (email, token, subscribed_at) "
                "VALUES (?, ?, ?)", (email, token, _now()))
            conn.commit()
            return "pending", token

        token, confirmed_at, unsubscribed_at = row
        if confirmed_at and not unsubscribed_at:
            return "confirmed", token
        conn.execute(
            f"UPDATE {table} SET subscribed_at = ?, confirmed_at = NULL, "
            "unsubscribed_at = NULL WHERE email = ?", (_now(), email))
        conn.commit()
        return "pending", token
    finally:
        conn.close()


def confirm(token, env=None, list_name=LIST_COT):
    """Mark the token's address confirmed. Returns the email, or None.

    Idempotent, and it clears any unsubscribe: the link only exists in mail the
    address received, so a click is the owner speaking, whatever the row said.
    """
    table = table_for(list_name)
    if not token:
        return None
    conn = _connect(env)
    try:
        row = conn.execute(f"SELECT email FROM {table} WHERE token = ?",
                           (token,)).fetchone()
        if row is None:
            return None
        conn.execute(
            f"UPDATE {table} SET confirmed_at = COALESCE(confirmed_at, ?), "
            "unsubscribed_at = NULL WHERE token = ?", (_now(), token))
        conn.commit()
        return row[0]
    finally:
        conn.close()


def unsubscribe(token, env=None, list_name=LIST_COT):
    """Mark the token's address unsubscribed. Returns the email, or None.

    The row is kept, not deleted: the token must keep answering (so a second
    click of the same link says "already done" rather than "unknown link"), and
    a later re-subscribe goes back through confirmation because confirmed_at is
    what the fan-out reads, not the row's existence.
    """
    table = table_for(list_name)
    if not token:
        return None
    conn = _connect(env)
    try:
        row = conn.execute(f"SELECT email FROM {table} WHERE token = ?",
                           (token,)).fetchone()
        if row is None:
            return None
        conn.execute(
            f"UPDATE {table} SET unsubscribed_at = COALESCE(unsubscribed_at, ?) "
            "WHERE token = ?", (_now(), token))
        conn.commit()
        return row[0]
    finally:
        conn.close()


def confirmed_subscribers(env=None, list_name=LIST_COT):
    """[(email, token)] the weekly fan-out sends to, oldest subscription first."""
    table = table_for(list_name)
    conn = _connect(env)
    try:
        return conn.execute(
            f"SELECT email, token FROM {table} "
            "WHERE confirmed_at IS NOT NULL AND unsubscribed_at IS NULL "
            "ORDER BY subscribed_at").fetchall()
    finally:
        conn.close()


#: A row's state, in the words the admin page uses. One rule for every reader,
#: because the three timestamps admit a fourth combination (confirmed AND
#: unsubscribed) that only reads unambiguously once it is named: that address
#: gets nothing, whatever its confirmed_at says.
STATUS_ACTIVE = "active"
STATUS_UNCONFIRMED = "unconfirmed"
STATUS_UNSUBSCRIBED = "unsubscribed"


def status_of(confirmed_at, unsubscribed_at):
    if unsubscribed_at:
        return STATUS_UNSUBSCRIBED
    return STATUS_ACTIVE if confirmed_at else STATUS_UNCONFIRMED


def subscriber_rows(env=None, list_name=LIST_COT):
    """Every address ever entered, for the admin page, newest first.

    [(email, status, subscribed_at, confirmed_at, unsubscribed_at)]. The token is
    left out HERE, at the query, rather than dropped by the page: it is a
    capability URL, so whoever reads it can unsubscribe that address with no other
    credential, and a column that never leaves the database cannot be rendered,
    logged or exported by a later change to the page.
    """
    table = table_for(list_name)
    conn = _connect(env)
    try:
        rows = conn.execute(
            "SELECT email, subscribed_at, confirmed_at, unsubscribed_at "
            f"FROM {table} ORDER BY subscribed_at DESC").fetchall()
    finally:
        conn.close()
    return [(email, status_of(confirmed, unsub), subscribed, confirmed, unsub)
            for email, subscribed, confirmed, unsub in rows]


#: Seconds before a stuck SMTP connection gives up. smtplib's default is to wait
#: forever, and two of the three callers run inside a web request (the subscribe
#: form's confirmation and the admin page's Send button), where forever is a hung
#: page and a worker thread that never comes back.
SMTP_TIMEOUT_SECONDS = 60


def _smtp(env=None, smtp_factory=None):
    from cotmetrics.weekly_email import SMTP_HOST, SMTP_PORT
    factory = smtp_factory or (lambda: smtplib.SMTP_SSL(
        SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS))
    return factory()


def _list_query(list_name):
    """The list's query parameter for email links. Empty for the cot list, so the links
    in every email already sent (which carry no list) keep meaning what they meant."""
    return "" if (list_name or LIST_COT) == LIST_COT else f"list={list_name}&"


def unsubscribe_url(token, env=None, list_name=LIST_COT):
    return f"{base_url(env)}/unsubscribe?{_list_query(list_name)}token={token}"


def confirm_url(token, env=None, list_name=LIST_COT):
    return f"{base_url(env)}/confirm?{_list_query(list_name)}token={token}"


def send_confirmation(email, token, env=None, smtp_factory=None, list_name=LIST_COT):
    """Mail the double-opt-in link. Raises WeeklyEmailNotConfigured when the
    EMAIL_* variables are absent, so the form can say so instead of pretending."""
    from cotmetrics.weekly_email import email_config
    sender, _receiver, password = email_config(env)
    table_for(list_name)
    link = confirm_url(token, env, list_name)

    msg = MIMEText(
        f"<p>Someone (hopefully you) asked to receive {LIST_TITLES[list_name]} "
        f"at this address.</p>"
        f"<p><a href=\"{link}\">Confirm your subscription</a> to start getting "
        f"it {LIST_WHEN[list_name]}.</p>"
        f"<p style=\"color:#888;font-size:12px\">If this wasn't you, ignore this "
        f"email and nothing more will be sent.</p>", "html")
    msg["Subject"] = ("Confirm your COT Analyzer weekly email" if list_name == LIST_COT
                      else "Confirm your weekly Consensus snapshot email")
    msg["From"] = sender
    msg["To"] = email

    server = _smtp(env, smtp_factory)
    try:
        server.login(sender, password)
        server.sendmail(sender, email, msg.as_string())
    finally:
        server.quit()
    utils.cot_logger.info(
        f"subscribers: {list_name} confirmation link sent to {email}.")


def send_weekly_to_subscribers(env=None, smtp_factory=None, edition=None):
    """The fan-out: the operator's edition, per subscriber, with their own link.

    The edition is built once (or handed in by send_weekly_everywhere, which built
    it for the operator copy) and only the message is rebuilt per recipient. One
    failed recipient is logged and skipped, never fatal: this runs after the
    ledger's send has succeeded, so raising here could not trigger a retry that
    helps anyone. Returns how many were sent.
    """
    subs = confirmed_subscribers(env)
    if not subs:
        return 0

    from cotmetrics.weekly_email import email_config

    import crowd_email
    sender, _receiver, password = email_config(env)
    edition = edition or crowd_email.current_edition()

    sent = 0
    server = _smtp(env, smtp_factory)
    try:
        server.login(sender, password)
        for email, token in subs:
            try:
                msg = crowd_email.build_message(
                    edition, sender, email, base_url(env),
                    unsubscribe_url=unsubscribe_url(token, env))
                server.sendmail(sender, email, msg.as_string())
                sent += 1
            except Exception as e:
                utils.cot_logger.error(
                    f"subscribers: weekly send to {email} failed, skipping: {e}")
    finally:
        server.quit()
    utils.cot_logger.info(
        f"subscribers: weekly board sent to {sent}/{len(subs)} subscribers.")
    return sent


def send_weekly_everywhere(env=None):
    """What the store poller hands to weekly_email_trigger.maybe_send.

    The operator copy first, and only its failure propagates: maybe_send records
    the week as sent when this returns, so an exception from the fan-out would
    re-send next tick to every subscriber who already got theirs. Fan-out
    problems are per-recipient log lines instead.

    Building the edition counts as the operator half: an empty board raises
    before anyone is mailed, and the ledger retries next poll.
    """
    import crowd_email
    edition = crowd_email.current_edition()
    crowd_email.send_operator_copy(env=env, edition=edition)
    try:
        send_weekly_to_subscribers(env=env, edition=edition)
    except Exception as e:
        utils.cot_logger.error(
            f"subscribers: weekly fan-out failed after the operator send: {e}")


def send_consensus_everywhere(edition=None, env=None, smtp_factory=None):
    """The weekly consensus email: the operator copy, then every confirmed subscriber
    of the consensus list, each with their own unsubscribe link. Returns how many
    subscribers were sent (the operator copy not counted).

    The same contract as send_weekly_everywhere: only the operator copy's failure
    propagates (the caller records the week as sent when this returns, so an
    exception after some subscribers were mailed would re-mail them all next run);
    one failed subscriber is logged and skipped. `edition` defaults to the newest
    week (consensus_email.edition).
    """
    from cotmetrics.weekly_email import email_config

    import consensus_email
    sender, receiver, password = email_config(env)
    edition = edition or consensus_email.edition()
    subs = confirmed_subscribers(env, LIST_CONSENSUS)

    server = _smtp(env, smtp_factory)
    try:
        server.login(sender, password)
        operator = consensus_email.build_message(edition, sender, receiver)
        server.sendmail(sender, receiver, operator.as_string())
        sent = skipped = 0
        for email, token in subs:
            if email == normalize_email(receiver):
                skipped += 1  # the operator already has this week's copy
                continue
            try:
                msg = consensus_email.build_message(
                    edition, sender, email,
                    unsubscribe_url=unsubscribe_url(token, env, LIST_CONSENSUS))
                server.sendmail(sender, email, msg.as_string())
                sent += 1
            except Exception as e:
                utils.cot_logger.error(
                    f"subscribers: consensus send to {email} failed, skipping: {e}")
    finally:
        server.quit()
    # Said as "N of M" over the subscribers actually mailed, with the operator's own
    # subscription named, so "0/1" never reads as a failure when the one subscriber
    # is the operator and already had the copy above.
    others = len(subs) - skipped
    note = " (the operator's own subscription was covered by the operator copy)" \
        if skipped else ""
    utils.cot_logger.info(
        f"subscribers: consensus {edition.week} sent to the operator and "
        f"{sent} of {others} other subscribers{note}.")
    return sent
