"""The weekly consensus email, its mailing list, and the once-a-week send.

What these pin: the email is the top of the newest week's page (bottom line, calls, drivers,
herd trader, catalysts) with the page's dot markers dropped and a link to that week's own
dated file; the consensus list is independent of the COT list (its own tokens, its own
links that say which list they are for); the send mails the operator and every confirmed
consensus subscriber, each with their own unsubscribe link; and the trigger seeds without
sending, sends a newer week once, never an older one, and retries a failure.

Temp week files via CONSENSUS_DIR, a temp SQLite via COT_SUBSCRIBERS_DB, a stub SMTP; no
network and no real mailbox.
"""
import email
import importlib.util
import json
from pathlib import Path

import pytest

import consensus_email as ce
import subscribers

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "send_consensus_email.py"
_spec = importlib.util.spec_from_file_location("send_consensus_email", _SCRIPT)
sce = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sce)


def _doc(week):
    return {
        "schema": 1, "week": week, "period": "Dec 14–20, 2026",
        "bottom_line": "The crowd is split <on> stocks. The Fed is hawkish.",
        "stances": [],
        "scoreboard": {"columns": ["Asset", "Consensus call", "Agreement", "Why"],
                       "rows": [["Gold", "🟢 Lean bullish", "Medium", "x"],
                                ["Bitcoin", "🔴 Lean bearish", "Medium", "y"],
                                ["US dollar", "⚖️ Split", "Low", "z"]]},
        "drivers": {"intro": "i", "table": {
            "columns": ["#", "Driver", "What happened", "Who it moves",
                        "How the crowd is reacting"],
            "rows": [["1", "🎅 Relief rally", "up 6%", "All", "⚖️ TV buys it"]]}},
        "herd_trader": {"summary": "Still hedged.", "table": {
            "columns": ["Position", "Size", "Conviction", "Why the herd holds it"],
            "rows": [["🟢 Long gold", "Small", "Medium", "why"]]}},
        "catalysts": ["Wed Dec 23: PCE."],
    }


@pytest.fixture
def weeks(tmp_path, monkeypatch):
    d = tmp_path / "consensus"
    d.mkdir()
    for week in ("2026-12-13", "2026-12-20"):
        (d / f"{week}.json").write_text(json.dumps(_doc(week)), encoding="utf-8")
    monkeypatch.setenv("CONSENSUS_DIR", str(d))
    return d


@pytest.fixture
def env(tmp_path):
    return {
        subscribers.DB_ENV: str(tmp_path / "subs.db"),
        subscribers.BASE_URL_ENV: "https://example.test",
        "EMAIL_USER": "sender@example.test",
        "RECEIVER_EMAIL_USER": "operator@example.test",
        "EMAIL_PASSWORD": "app-password",
        sce.STATE_ENV: str(tmp_path / "ledger.json"),
    }


class StubSMTP:
    def __init__(self, fail_for=()):
        self.fail_for = set(fail_for)
        self.sent = []

    def login(self, user, password):
        pass

    def sendmail(self, sender, to, message):
        if to in self.fail_for:
            raise RuntimeError(f"mailbox unavailable: {to}")
        self.sent.append((to, message))

    def quit(self):
        pass


def _html(message):
    msg = email.message_from_string(message)
    parts = {p.get_content_type(): p.get_payload(decode=True).decode("utf-8")
             for p in msg.walk() if not p.is_multipart()}
    return msg, parts


# ── the email ─────────────────────────────────────────────────────────────────

def test_the_edition_is_the_newest_week_and_links_its_dated_page(weeks):
    ed = ce.edition()
    assert ed.week == "2026-12-20"
    assert ed.url == "https://consensus.bluemagicai.com/week-2026-12-20.html"
    assert ed.subject == "Consensus snapshot: Week 51 (Dec 14–20, 2026)"
    assert ed.preheader == "The crowd is split <on> stocks."
    assert ce.edition("2026-12-13").week == "2026-12-13"
    with pytest.raises(LookupError):
        ce.edition("2025-01-01")


def test_the_body_escapes_text_drops_markers_and_colours_calls(weeks):
    ed = ce.edition()
    page = ce.render_html(ed, "https://example.test/unsubscribe?x")
    assert "split &lt;on&gt; stocks" in page
    for marker in ("🟢", "🔴", "⚖️"):
        assert marker not in page
    assert f"color:{ce.POS};\">Lean bullish" in page
    assert f"color:{ce.NEG};\">Lean bearish" in page
    assert "Relief rally" in page and "TV buys it" in page and "PCE." in page
    assert ed.url in page and "Unsubscribe" in page
    assert "Gold: Lean bullish (Medium agreement)" in ed.body_text


def test_the_message_has_text_html_and_a_list_unsubscribe_header(weeks):
    msg, parts = _html(ce.build_message(ce.edition(), "s@x.test", "r@x.test",
                                        unsubscribe_url="https://u.test/x").as_string())
    assert msg["List-Unsubscribe"] == "<https://u.test/x>"
    assert "Unsubscribe: https://u.test/x" in parts["text/plain"]
    assert "https://u.test/x" in parts["text/html"]
    bare = ce.build_message(ce.edition(), "s@x.test", "r@x.test")
    assert bare["List-Unsubscribe"] is None


# ── the list ──────────────────────────────────────────────────────────────────

def test_the_consensus_list_is_independent_of_the_cot_list(env):
    _, cot = subscribers.subscribe("reader@example.com", env)
    _, con = subscribers.subscribe("reader@example.com", env,
                                   list_name=subscribers.LIST_CONSENSUS)
    assert cot != con
    subscribers.confirm(con, env, list_name=subscribers.LIST_CONSENSUS)
    assert subscribers.confirmed_subscribers(env) == []
    assert subscribers.confirmed_subscribers(env, subscribers.LIST_CONSENSUS) == [
        ("reader@example.com", con)]
    # A token answers only on its own list.
    assert subscribers.unsubscribe(con, env) is None
    assert subscribers.unsubscribe(con, env, list_name="consensus") == "reader@example.com"
    with pytest.raises(ValueError):
        subscribers.subscribe("a@example.com", env, list_name="nope")


def test_links_name_the_list_except_the_cot_list(env):
    assert subscribers.unsubscribe_url("T", env) == "https://example.test/unsubscribe?token=T"
    assert (subscribers.unsubscribe_url("T", env, "consensus")
            == "https://example.test/unsubscribe?list=consensus&token=T")
    smtp = StubSMTP()
    subscribers.send_confirmation("a@example.com", "T", env, smtp_factory=lambda: smtp,
                                  list_name="consensus")
    (to, message), = smtp.sent
    assert "confirm?list=consensus&amp;token=T" in message or \
        "confirm?list=consensus&token=T" in message
    assert "Consensus snapshot" in message


# ── the send ──────────────────────────────────────────────────────────────────

def test_the_send_mails_the_operator_then_each_subscriber_with_their_link(weeks, env):
    tokens = {}
    for addr in ("a@example.com", "b@example.com", "operator@example.test"):
        _, tokens[addr] = subscribers.subscribe(addr, env, list_name="consensus")
        subscribers.confirm(tokens[addr], env, list_name="consensus")
    subscribers.subscribe("pending@example.com", env, list_name="consensus")

    smtp = StubSMTP(fail_for={"a@example.com"})
    sent = subscribers.send_consensus_everywhere(env=env, smtp_factory=lambda: smtp)
    assert sent == 1  # a@ failed and was skipped; the operator is not double-mailed
    assert [to for to, _ in smtp.sent] == ["operator@example.test", "b@example.com"]
    msg, parts = _html(smtp.sent[1][1])
    assert msg["List-Unsubscribe"] == (f"<https://example.test/unsubscribe?list=consensus"
                                       f"&token={tokens['b@example.com']}>")


# ── the trigger ───────────────────────────────────────────────────────────────

def test_the_trigger_is_off_unless_enabled(weeks, env):
    assert sce.maybe_send(env, send=lambda: pytest.fail("sent")) == "disabled"


def test_the_trigger_seeds_then_sends_a_newer_week_once(weeks, env):
    env[sce.ENABLE_ENV] = "1"
    calls = []
    assert sce.maybe_send(env, send=lambda: calls.append(1), newest="2026-12-13") == "seeded"
    assert calls == []
    assert sce.maybe_send(env, send=lambda: calls.append(1), newest="2026-12-13") \
        == "already-sent"
    assert sce.maybe_send(env, send=lambda: calls.append(1)) == "sent"
    assert sce.maybe_send(env, send=lambda: calls.append(1)) == "already-sent"
    # An older week added later is never mailed.
    assert sce.maybe_send(env, send=lambda: calls.append(1), newest="2026-12-06") \
        == "already-sent"
    assert calls == [1]


def test_a_failed_send_leaves_the_ledger_for_a_retry(weeks, env):
    env[sce.ENABLE_ENV] = "yes"
    sce.maybe_send(env, newest="2026-12-13")

    def boom():
        raise RuntimeError("smtp down")
    assert sce.maybe_send(env, send=boom) == "failed"
    assert sce.maybe_send(env, send=lambda: None) == "sent"


def test_the_env_file_is_parsed_for_the_wanted_keys_only(tmp_path):
    f = tmp_path / ".env"
    f.write_text('EMAIL_USER="me@x.test"\nCOT_ADMIN_PASSWORD=secret\n'
                 "CONSENSUS_EMAIL=1\nEMAIL_USER='later@x.test'\n", encoding="utf-8")
    got = sce.read_env_file(f)
    assert got == {"EMAIL_USER": "later@x.test", "CONSENSUS_EMAIL": "1"}
    assert sce.resolve_env(f, base={"CONSENSUS_EMAIL": "0"})["CONSENSUS_EMAIL"] == "0"


def test_the_log_does_not_count_the_operators_own_subscription_as_missed(weeks, env,
                                                                      monkeypatch):
    """An operator subscribed to their own list got the operator copy; the log said
    '0/1 subscribers', which read as a failed send."""
    lines = []
    monkeypatch.setattr(subscribers.utils.cot_logger, "info", lines.append)
    _, t = subscribers.subscribe("operator@example.test", env, list_name="consensus")
    subscribers.confirm(t, env, list_name="consensus")
    smtp = StubSMTP()
    assert subscribers.send_consensus_everywhere(env=env, smtp_factory=lambda: smtp) == 0
    assert [to for to, _ in smtp.sent] == ["operator@example.test"]
    assert any("0 of 0 other subscribers (the operator's own subscription" in line
               for line in lines)
