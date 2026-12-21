"""Mail the weekly consensus email once, when a new week is live on consensus.bluemagicai.com.

Run by publish_consensus.sh right after a publish that succeeded (the hourly cron on the
VPS), with the same CONSENSUS_DIR, so the week it mails is the week the site now shows.
What it sends is subscribers.send_consensus_everywhere: the operator copy (RECEIVER_EMAIL_USER)
and every confirmed subscriber of the consensus list, each with their own unsubscribe link.
The email itself is consensus_email.

The same two guards as the COT email's trigger (weekly_email_trigger), for the same reasons:

* **Opt-in.** Nothing is sent unless CONSENSUS_EMAIL=1 (in the environment or in .env).
  The Mac runs this script too, by hand, and must not mail the list.
* **Once per week, recorded on disk**, in consensus_email.json beside the subscriber DB
  (CONSENSUS_EMAIL_STATE overrides it). Written only after a send that returned, so a
  failed send is retried by the next hourly run. The FIRST run seeds the ledger at the
  newest week WITHOUT sending: switching the flag on is not itself a new week. Only a week
  newer than the ledger's is mailed, so adding an older week's file never sends it.

From .env it takes only the variables in ENV_KEYS, by parsing rather than sourcing (the
same rule as publish_surveys.sh: the server's .env holds other credentials this job has
no business loading, and sourcing executes whatever a value contains). The environment wins
over .env.

    PYTHONPATH=src .venv/bin/python scripts/send_consensus_email.py           # cron
    PYTHONPATH=src .venv/bin/python scripts/send_consensus_email.py --preview OUT.html
    PYTHONPATH=src .venv/bin/python scripts/send_consensus_email.py --send-now  # operator only

--preview writes this week's email as HTML and sends nothing. --send-now mails this week's
email to the operator address only, now, ledger untouched: a test of the mail setup.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ENABLE_ENV = "CONSENSUS_EMAIL"
STATE_ENV = "CONSENSUS_EMAIL_STATE"
ENV_KEYS = ("EMAIL_USER", "RECEIVER_EMAIL_USER", "EMAIL_PASSWORD", ENABLE_ENV, STATE_ENV,
            "COT_SUBSCRIBERS_DB", "COT_PUBLIC_BASE_URL", "COTMETRICS_DB")
_TRUE = {"1", "true", "yes", "on"}


def read_env_file(path, keys=ENV_KEYS):
    """{key: value} for the wanted keys in a .env file: the last KEY=value line of each,
    surrounding quotes stripped. Absent file, absent keys: nothing."""
    out = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        key, sep, val = line.strip().partition("=")
        if not sep or key.strip() not in keys:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        out[key.strip()] = val
    return out


def resolve_env(env_file, base=None):
    env = dict(read_env_file(env_file))
    env.update(os.environ if base is None else base)
    return env


def enabled(env):
    return str(env.get(ENABLE_ENV, "")).strip().lower() in _TRUE


def state_path(env):
    override = env.get(STATE_ENV)
    if override:
        return Path(override)
    import subscribers
    return subscribers.db_path(env).parent / "consensus_email.json"


def maybe_send(env, send=None, newest=None):
    """Send this week's email if it is new. Returns what it did, for the log:
    'disabled', 'no-week', 'seeded', 'already-sent', 'sent' or 'failed'."""
    if not enabled(env):
        return "disabled"
    import consensus_page
    import weekly_email_trigger as ledger

    if newest is None:
        weeks = consensus_page.weeks()
        newest = weeks[0] if weeks else None
    if not newest:
        return "no-week"

    path = state_path(env)
    last = ledger.read_last_sent(path)
    if last is None:
        ledger.write_last_sent(path, newest)
        return "seeded"
    if newest <= last:
        return "already-sent"

    try:
        if send is None:
            import consensus_email
            import subscribers
            send = lambda: subscribers.send_consensus_everywhere(  # noqa: E731
                consensus_email.edition(newest), env=env)
        send()
    except Exception as e:
        print(f"send_consensus_email: send failed for {newest}, will retry next run: {e}",
              file=sys.stderr)
        return "failed"
    ledger.write_last_sent(path, newest)
    return "sent"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", default=None,
                    help="the .env to read mail settings from (default: the checkout's)")
    ap.add_argument("--preview", metavar="OUT_HTML",
                    help="write this week's email as HTML and send nothing")
    ap.add_argument("--send-now", action="store_true",
                    help="mail this week's email to the operator address only, now")
    args = ap.parse_args(argv)

    repo = Path(__file__).resolve().parent.parent
    env = resolve_env(args.env_file or repo / ".env")
    # Into the process environment too: cotmetrics resolves COTMETRICS_DB (and so the
    # subscriber DB's default folder) from os.environ when it is imported.
    for key in ENV_KEYS:
        if key in env:
            os.environ.setdefault(key, env[key])

    import consensus_email
    if args.preview:
        ed = consensus_email.edition()
        Path(args.preview).write_text(consensus_email.render_html(ed, "#unsubscribe"),
                                      encoding="utf-8")
        print(f"send_consensus_email: wrote {ed.subject!r} to {args.preview}")
        return 0
    if args.send_now:
        from cotmetrics.weekly_email import email_config

        import subscribers
        sender, receiver, password = email_config(env)
        ed = consensus_email.edition()
        server = subscribers._smtp(env)
        try:
            server.login(sender, password)
            server.sendmail(sender, receiver,
                            consensus_email.build_message(ed, sender, receiver).as_string())
        finally:
            server.quit()
        print(f"send_consensus_email: sent {ed.subject!r} to the operator address")
        return 0

    result = maybe_send(env)
    print(f"send_consensus_email: {result}")
    return 1 if result == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
