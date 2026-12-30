"""The Nasdaq's news card: the hand-kept notes, the turns they sit on, and the page's card.

What is pinned: the notes are well formed and in this page's own terms, a turn is a high or
low that a 6% move followed, a turn with no note is reported and never invented, and the
card says a story with no headline is one. Store-free.
"""
import json
import re
from dataclasses import replace
from datetime import date

import pytest

from components import market_internals_static as st
from components import nasdaq_news as news
from components import nasdaq_news_card as card
from tests.test_market_internals_static import _snap, _snap_with_news
from tests.test_sentiment import COLORS


def test_the_notes_are_in_order_one_a_session_and_fit_the_chart():
    dates = [n.date for n in news.NOTES]
    assert dates == sorted(set(dates)) and dates[0] >= news.START
    for n in news.NOTES:
        assert date.fromisoformat(n.date).weekday() < 5, n.date
        assert n.kind in (news.NEWS, news.STORY) and n.turn in ("", news.HIGH, news.LOW)
        assert 0 < len(n.label) <= 26 and n.text.endswith("."), n.label
        assert "\u2014" not in n.label + n.text


def test_no_note_names_its_source_or_claims_a_cause():
    for n in news.NOTES:
        assert not re.search(r"\b(CMR|he said|his view|because of|caused|drove)\b", n.label + " " + n.text, re.I), n


def test_turns_need_the_move_after_them_and_alternate():
    path = [100, 104, 110, 107, 102, 99, 103, 108, 104]
    days = [f"2026-01-{i + 1:02d}" for i in range(len(path))]
    # 110 falls 10% to 99, which rises 9% to 108; the last high has only fallen 3.7%.
    assert news.turns(days, path, path) == [("2026-01-01", news.LOW), ("2026-01-03", news.HIGH), ("2026-01-06", news.LOW)]
    assert news.turns(days, path, path, swing=0.5) == []
    assert news.turns([], [], []) == []


def test_a_turn_without_its_note_is_reported_and_a_stale_note_too():
    path = [100, 110, 99, 108, 101]
    days = ("2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08")
    h = replace(_snap().history, dates=days, price=tuple(path), bars=tuple((p, p, p, p, 0) for p in path))
    notes = (news.Note("2026-01-05", "A high", "It was.", news.NEWS, news.HIGH),
             news.Note("2026-01-08", "Not a low", "It was not.", news.NEWS, news.LOW))
    missing = news.missing_turns(h, notes)
    assert ("2026-01-06", news.LOW) in missing and ("2026-01-05", news.HIGH) not in missing
    assert news.stale_turns(h, notes) == [("2026-01-08", news.LOW)]
    assert news.missing_turns(None) == news.stale_turns(None) == []
    assert news.missing_turns(replace(h, bars=None), notes) == []


def test_the_card_lists_every_note_the_history_holds_as_text(monkeypatch):
    snap = _snap_with_news(monkeypatch)
    d = snap.history.dates
    page = st.render(snap, COLORS)
    body = page.split(f"<h2>{card.TITLE}</h2>")[1].split("</section>")[0]
    data = json.loads(re.search(rf'id="{card.CARD_ID}-notes">(.*?)</script>', body, re.S).group(1))
    assert [n[0] for n in data] == [d[-9], d[-4]]                      # the third is not in the history
    assert body.count("<li><button") == 2 and "A &lt;high&gt;" in body and "Something &amp; something." in body
    assert body.count("No headline</span>") == 1                       # only the story says so
    assert body.index("The mood") < body.index("A &lt;high&gt;", body.index("<ol>"))   # newest first
    assert f'data-history="{st.HISTORY_ID}"' in body and f'<a href="#{card.CARD_ID}">News</a>' in page
    pressed = re.findall(r'data-sessions="(\d+)" aria-pressed="true"', body)
    assert pressed == ["63"]                                           # opens on three months


@pytest.mark.parametrize("history", [None, "no bars", "no notes"])
def test_the_card_is_left_out_with_nothing_to_draw(history, monkeypatch):
    snap = _snap_with_news(monkeypatch)
    if history == "no notes":
        monkeypatch.setattr(news, "NOTES", ())
    snap = replace(snap, history=None if history is None else
                   replace(snap.history, bars=None) if history == "no bars" else snap.history)
    page = st.render(snap, COLORS)
    assert card.TITLE + "</h2>" not in page and f'href="#{card.CARD_ID}"' not in page


def test_full_width_is_one_toggle_offered_only_where_the_window_is_wider_than_the_page(monkeypatch):
    snap = _snap_with_news(monkeypatch)
    page = "".join(card.body(snap.history, COLORS.bull, COLORS.bear, "history"))
    assert page.count("data-wide") == 1
    assert '<button type="button" data-wide aria-pressed="false">Full width</button>' in page
    # Below the page's column, gutters and a little to gain, the button is not shown.
    assert "@media (max-width: 1259px) { .nwide { display: none; } }" in card.STYLE
    # clientWidth, not 100vw: a scrollbar must not push the page sideways.
    assert "vw" not in card.STYLE and "root.clientWidth" in card.SCRIPT


@pytest.mark.parametrize("held, read", [("2026-12-24\n", "2026-12-24"), ("soon", None), ("", None), (None, None)])
def test_the_checked_date_is_read_from_its_file_or_unknown(tmp_path, held, read):
    path = tmp_path / "news_checked.txt"
    if held is not None:
        path.write_text(held)
    assert news.checked_through({news.CHECKED_ENV: str(path)}) == read
    assert news.checked_through({}) is None


def test_the_date_under_the_chart_is_the_check_not_the_last_note():
    notes = [news.Note("2026-12-17", "A story", "It was.")]
    assert card.as_of(notes, "2026-12-24") == "News checked through Dec 24, 2026. Latest note: Dec 17, 2026."
    # A note newer than the check was itself a look at the news.
    assert card.as_of(notes, "2026-12-11") == "News checked through Dec 17, 2026."
    assert card.as_of(notes, None) == "Latest note: Dec 17, 2026."


def test_save_image_waits_for_full_width_and_carries_the_page_s_caveats(monkeypatch):
    snap = _snap_with_news(monkeypatch)
    page = "".join(card.body(snap.history, COLORS.bull, COLORS.bear, "history"))
    assert '<button type="button" data-save hidden>Save image</button>' in page
    assert "save.hidden = !on" in card.SCRIPT
    # The picture travels without the page, so it says these itself.
    assert "Context, not signal." in card.SCRIPT and "data-news-asof" in page
    assert "no headline" in card.SCRIPT
