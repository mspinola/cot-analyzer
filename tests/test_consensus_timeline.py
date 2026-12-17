"""The year page: which stories count as persisting, and what the page shows for them."""
import consensus_timeline as tl


def _docs(present, start="2026-03-01", story="hawkish-fed", n=None):
    """Weekly docs from `start` (a Sunday); `present` is the weeks (0-based) the story is in."""
    from datetime import date, timedelta
    d0 = date.fromisoformat(start)
    docs = []
    for i in range(n or max(present) + 1):
        stories = [{"id": story, "title": "Hawkish Fed", "emoji": "", "theme": "Fed and rates",
                    "mood": "fear", "voices": 10 + i, "of": 40, "line": "Hikes <are> back"}] \
            if i in present else []
        docs.append({"week": (d0 + timedelta(days=7 * i)).isoformat(), "stories": stories})
    return docs


def test_three_weeks_in_four_make_a_story_and_one_or_two_do_not():
    assert len(tl.build(_docs({0, 1, 2})).kept) == 1
    assert len(tl.build(_docs({0, 1, 3})).kept) == 1        # one quiet week is bridged
    assert tl.build(_docs({0, 1}, n=6)).kept == []
    assert tl.build(_docs({0, 2, 4, 6})).kept == []         # every other week never sticks
    one = tl.build(_docs({0}, n=6))
    assert one.kept == [] and one.watching == [] and len(one.dropped) == 1


def test_two_quiet_weeks_end_a_run_and_only_qualifying_runs_are_drawn():
    t = tl.build(_docs({0, 1, 2, 5, 9, 10, 11, 12}))
    runs = t.kept[0].runs
    assert [(r.end - r.start + 1, r.present) for r in runs] == [(3, 3), (4, 4)]


def test_two_weeks_running_at_the_newest_week_is_on_watch():
    t = tl.build(_docs({4, 5}))
    assert t.kept == [] and [s.id for s in t.watching] == ["hawkish-fed"]
    assert tl.build(_docs({4, 5}, n=9)).watching == []      # long gone: dropped


def test_a_mid_week_file_sits_in_the_sunday_slot_before_it():
    assert tl.slot_of("2026-12-16").isoformat() == "2026-12-13"
    assert tl.slot_of("2026-12-20").isoformat() == "2026-12-20"
    t = tl.build(_docs({0}, start="2026-12-06", n=1) + [
        {"week": "2026-12-16", "stories": []}])
    assert t.last - min(t.dates) == 1 and t.label(t.last) == "Dec 16"


def test_a_story_that_crosses_the_year_end_is_clipped_to_each_year():
    t = tl.build(_docs({0, 1, 2, 3}, start="2026-12-13"))   # Dec 13, 20, 27, Jan 3
    assert t.years == [2027, 2026]
    _w, kept26, _, _, now26 = tl.year_view(t, 2026)
    _w, kept27, _, _, now27 = tl.year_view(t, 2027)
    assert kept26[0].runs[0].present == 3 and now26 is None
    assert kept27[0].runs[0].present == 1 and kept27[0].runs[0].start == 0 and now27 == 0
    assert tl.page_name(2027, t.years) == "timeline.html"
    assert tl.page_name(2026, t.years) == "timeline-2026.html"
    assert 'href="timeline-2026.html">2026</a>' in tl.render(t, 2027)


def test_the_page_draws_a_kept_story_and_escapes_its_text():
    out = tl.render(tl.build(_docs({0, 1, 2, 3})), 2026)
    assert "<svg" in out and "Hawkish Fed" in out and "1 story made it" in out
    assert "Hikes &lt;are&gt; back" in out and "<are>" not in out


def test_the_first_weeks_say_when_bars_can_appear_and_list_the_running_stories():
    out = tl.render(tl.build(_docs({0})), 2026)
    assert "<svg" not in out
    assert "the first bars can appear after 2 more" in out
    assert "In the running" in out and "New this week, 2 more weeks to stick" in out


def test_this_weeks_new_story_is_not_counted_as_come_and_gone():
    docs = _docs({0, 1, 2, 3, 4, 5})
    docs[5]["stories"].append({"id": "new-one", "title": "New one", "theme": "Crypto",
                               "mood": "mixed", "voices": 5, "of": 40})
    docs[0]["stories"].append({"id": "flash", "title": "Flash", "theme": "Crypto",
                               "mood": "mixed", "voices": 5, "of": 40})
    out = tl.render(tl.build(docs), 2026)
    assert "1 came and went" in out and "The 1 story that did not stick" in out
