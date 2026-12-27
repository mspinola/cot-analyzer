"""The weekly consensus job's two scripts: the checker that gates a week's file, and the
gatherer's date and feed handling (no network here)."""
import datetime as dt
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
WEEKS = Path(__file__).resolve().parent.parent / "consensus"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check = _load("consensus_check")
gather = _load("consensus_gather")

VOICES = {"A": {"name": "A"}, "B": {"name": "B"}, "F": {"name": "F", "callout": True}}


def _week(tmp_path, **kw):
    doc = {"schema": 1, "week": "2026-12-27", "bottom_line": "Split.",
           "stances": [
               {"source": "A", "group": "Newsletters", "asset": "Gold", "stance": -2},
               {"source": "B", "group": "Newsletters", "asset": "Gold", "stance": -1},
               {"source": "F", "group": "YouTube", "asset": "Gold", "stance": 2},
           ],
           "scoreboard": {"columns": ["Asset", "Consensus call", "Newsletters", "YouTube"],
                          "rows": [["Gold", "Bearish", "Bearish", "Bullish"]],
                          "row_assets": ["Gold"],
                          "camp_groups": {"Newsletters": "Newsletters", "YouTube": "YouTube"}}}
    doc.update(kw)
    p = tmp_path / f"{doc['week']}.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def test_every_committed_week_passes_the_checker():
    for p in sorted(WEEKS.glob("????-??-??.json")):
        errors, _ = check.check(p)
        assert not errors, (p.name, errors)


def test_a_clean_week_has_no_errors(tmp_path):
    errors, _ = check.check(_week(tmp_path), VOICES)
    assert errors == []


@pytest.mark.parametrize("text, side", [
    ("🟢 Buy the dip", 1), ("Lean bullish", 1), ("🔴 Bearish", -1), ("Sell on a pop", -1),
    ("Neutral", 0), ("⚖️ Split, leans bullish", None), ("Hawkish", None), ("", None),
    ("Bullish (short end)", 1),
])
def test_written_side_reads_the_call(text, side):
    assert check.written_side(text) == side


def test_a_camp_cell_that_contradicts_its_scores_is_an_error(tmp_path):
    sb = {"columns": ["Asset", "Newsletters"], "rows": [["Gold", "🟢 Bullish"]],
          "row_assets": ["Gold"], "camp_groups": {"Newsletters": "Newsletters"}}
    errors, _ = check.check(_week(tmp_path, scoreboard=sb), VOICES)
    assert any("mean is -1.5" in e for e in errors)


def test_out_of_range_and_duplicate_stances_are_errors(tmp_path):
    rows = [{"source": "A", "group": "Newsletters", "asset": "Gold", "stance": 3},
            {"source": "A", "group": "Newsletters", "asset": "Gold", "stance": 1},
            {"source": "B", "group": "Podcasts", "asset": "Oil", "stance": 1.5}]
    errors, _ = check.check(_week(tmp_path, stances=rows, scoreboard=None), VOICES)
    text = " | ".join(errors)
    assert "stance 3" in text and "twice" in text and "Podcasts" in text and "1.5" in text


def test_the_retired_fade_key_only_warns(tmp_path):
    rows = [{"source": "F", "group": "YouTube", "asset": "Gold", "stance": 1, "fade": True}]
    errors, warnings = check.check(_week(tmp_path, stances=rows, scoreboard=None), VOICES)
    assert not errors and any("'fade' key" in w for w in warnings)


def test_html_and_private_links_are_errors(tmp_path):
    errors, _ = check.check(_week(tmp_path, bottom_line="See <b>this</b> https://claude.ai/x"),
                            VOICES)
    assert any("HTML" in e for e in errors) and any("claude.ai" in e for e in errors)


def test_a_ragged_table_and_a_misnamed_file_are_errors(tmp_path):
    p = _week(tmp_path, numbers={"columns": ["a", "b"], "rows": [["1"]]})
    p2 = p.with_name("2027-01-03.json")
    p.rename(p2)
    errors, _ = check.check(p2, VOICES)
    assert any("1 cells for 2 columns" in e for e in errors)
    assert any("differs from the file name" in e for e in errors)


def test_unknown_sources_and_missing_camps_only_warn(tmp_path):
    rows = [{"source": "Z", "group": "Newsletters", "asset": "Gold", "stance": 0}]
    errors, warnings = check.check(_week(tmp_path, stances=rows, scoreboard=None), VOICES)
    assert not errors
    assert any("not in config" in w for w in warnings)
    assert any("Retail social" in w for w in warnings)


def test_every_committed_stance_source_is_in_the_source_list():
    names = set(check.registry())
    for p in sorted(WEEKS.glob("????-??-??.json")):
        for r in json.loads(p.read_text(encoding="utf-8"))["stances"]:
            assert r["source"] in names, (p.name, r["source"])


# --- the gatherer ---------------------------------------------------------------------

@pytest.mark.parametrize("day, week", [
    ("2026-12-20", "2026-12-20"),  # Sunday: itself
    ("2026-12-21", "2026-12-20"),  # a Monday catch-up run files under the week just gone
    ("2026-12-26", "2026-12-20"),  # Saturday too
    ("2026-12-27", "2026-12-27"),
])
def test_the_week_is_the_sunday_on_or_before(day, week):
    assert gather.week_of(dt.date.fromisoformat(day)).isoformat() == week


RSS = b"""<?xml version="1.0"?><rss version="2.0"
 xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Fed hikes</title><link>https://x/1</link><pubDate>Tue, 15 Dec 2026 14:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>Stay <b>defensive</b> &amp; long the dollar.</p>]]></content:encoded></item>
<item><title>Old</title><link>https://x/0</link><pubDate>Tue, 01 Dec 2026 14:00:00 GMT</pubDate></item>
<item><title>No date</title><link>https://x/2</link></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:media="http://search.yahoo.com/mrss/"><entry><title>Gold to 4000?</title>
<link rel="alternate" href="https://youtube.com/watch?v=1"/><published>2026-12-14T12:00:00+00:00</published>
<media:group><media:description>Why gold bottoms here</media:description></media:group></entry></feed>"""


def test_rss_items_are_parsed_and_windowed():
    start, end = gather.window(dt.date(2026, 12, 20))
    items = gather.in_window(gather.parse_feed(RSS), start, end)
    assert [i["title"] for i in items] == ["Fed hikes"]
    assert items[0]["text"] == "Stay defensive & long the dollar."


def test_youtube_atom_entries_carry_the_description():
    (item,) = gather.parse_feed(ATOM)
    assert item["link"].endswith("v=1") and item["text"] == "Why gold bottoms here"
    assert item["date"] == dt.datetime(2026, 12, 14, 12, tzinfo=dt.timezone.utc)


def test_a_voice_with_only_browser_reads_is_a_manual_todo(tmp_path):
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "Kobeissi", "group": "Newsletters",
                             "browser": ["https://x.com/KobeissiLetter"]},
                            start, end, tmp_path, {})
    assert r["status"] == "manual" and r["todo"] == ["open https://x.com/KobeissiLetter"]


def test_a_letter_that_only_comes_by_email_is_a_mail_todo(tmp_path):
    start, end = gather.window(dt.date(2026, 12, 27))
    r = gather.gather_voice({"name": "George Tkaczuk", "group": "Newsletters",
                             "mail": ["from:rcmfs.com newer_than:9d"]},
                            start, end, tmp_path, {})
    assert r["status"] == "manual" and r["todo"] == ["mail: from:rcmfs.com newer_than:9d"]


def test_local_files_count_only_when_new_this_week(tmp_path):
    import os
    ath = tmp_path / "42Macro" / "transcripts" / "ath"
    ath.mkdir(parents=True)
    new, old = ath / "261212trans_ath.pdf", ath / "261107trans_ath.pdf"
    new.write_bytes(b"%PDF")
    old.write_bytes(b"%PDF")
    ts = lambda d: dt.datetime(*d, tzinfo=dt.timezone.utc).timestamp()  # noqa: E731
    os.utime(new, (ts((2026, 12, 12)), ts((2026, 12, 12))))
    os.utime(old, (ts((2026, 11, 7)), ts((2026, 11, 7))))
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "42 Macro", "group": "Newsletters", "local": ["42macro_ath"]},
                            start, end, tmp_path, {})
    assert r["local_files"] == [str(new)] and r["status"] == "fetched"


def test_the_source_list_has_the_five_camps_and_three_callout_voices():
    voices = check.registry()
    assert {v["group"] for v in voices.values()} == set(check.CAMPS)
    assert sorted(n for n, v in voices.items() if v.get("callout")) == [
        "Anthony Pompliano", "Gareth Soloway", "RiskReversal Media (Dan Nathan)"]
    for key in (k for v in voices.values() for k in v.get("local", [])):
        assert key == "retail_social" or key in gather.LOCAL_SOURCES


def test_a_full_youtube_feed_that_starts_mid_week_gets_a_todo(tmp_path, monkeypatch):
    entries = "".join(  # 15 uploads, all on Dec 15 and 16: the week's start is cut off
        f'<entry><title>v{h}</title><link href="https://y/{h}"/>'
        f"<published>2026-12-{15 + h // 8}T{h % 8 + 10:02d}:00:00+00:00</published></entry>"
        for h in range(gather.YT_FEED_CAP))
    feed = f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()
    monkeypatch.setattr(gather, "fetch", lambda url, timeout=20: feed)
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "Busy", "group": "YouTube",
                             "youtube": ["UC" + "a" * 22]}, start, end, tmp_path, {})
    assert r["status"] == "fetched" and any("Videos tab" in t for t in r["todo"])


POD = b"""<?xml version="1.0"?><rss version="2.0"
 xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel>
<item><title>Retail Sales and Bond Gauge</title><link>https://omny.fm/shows/s/retail</link>
<pubDate>Wed, 16 Dec 2026 14:59:30 +0000</pubDate><description>Four segments</description>
<podcast:transcript url="https://api.omny.fm/t/1.srt" type="application/srt" language="en"/>
<podcast:transcript url="https://api.omny.fm/t/1.txt" type="text/plain" language="en"/></item>
<item><title>No script</title><link>https://omny.fm/shows/s/none</link>
<pubDate>Tue, 15 Dec 2026 14:00:00 +0000</pubDate></item>
<item><title>Old</title><link>https://omny.fm/shows/s/old</link>
<pubDate>Tue, 01 Dec 2026 14:00:00 +0000</pubDate>
<podcast:transcript url="https://api.omny.fm/t/0.txt" type="text/plain"/></item>
</channel></rss>"""


def test_transcripts_lose_their_cue_numbers_and_time_stamps():
    vtt = b"WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\n<v Tom>Oil is down.\n\n2\n" \
          b"00:00:04.000 --> 00:00:09.000\nOil is down.\nThe long end has peaked.\n"
    assert gather.transcript_text(vtt) == "Oil is down.\nThe long end has peaked."
    assert gather.transcript_text(b"[00:01:15] AI demand is intact &amp; rising") == \
        "AI demand is intact & rising"
    assert gather.transcript_text(b"word " * 100, limit=50).endswith("…[cut]")


def test_a_podcast_voice_gets_this_weeks_transcripts_saved_beside_it(tmp_path, monkeypatch):
    calls = []

    def fake(url, timeout=20):
        calls.append(url)
        return POD if url.endswith(".rss") else b"00:00:01 Stocks: slightly bearish."
    monkeypatch.setattr(gather, "fetch", fake)
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "Bloomberg", "group": "Mainstream media",
                             "podcasts": ["https://omny/p.rss", "https://omny/2.rss"]},
                            start, end, tmp_path, {})
    assert calls == ["https://omny/p.rss", "https://api.omny.fm/t/1.txt",
                     "https://omny/2.rss"]   # plain text, in-window only, cross-posts once
    assert r["status"] == "fetched" and [i["title"] for i in r["items"]] == [
        "Retail Sales and Bond Gauge", "No script"]
    (tmp_path / "voices").mkdir()
    assert gather.save_transcripts(r, tmp_path) == 1
    saved = Path(r["items"][0]["transcript_file"])
    assert saved.parent == tmp_path / "voices" / "bloomberg"
    assert "Stocks: slightly bearish." in saved.read_text()
    assert "TRANSCRIPT (read it): " + str(saved) in gather.voice_markdown(r)
    json.dumps([{k: str(v) for k, v in i.items()} for i in r["items"]])
    assert "transcript" not in r["items"][0]


def test_a_failed_transcript_keeps_the_episode_and_notes_the_error(tmp_path, monkeypatch):
    def fake(url, timeout=20):
        if not url.endswith(".rss"):
            raise OSError("gone")
        return POD
    monkeypatch.setattr(gather, "fetch", fake)
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "Bloomberg", "group": "Mainstream media",
                             "podcasts": ["https://omny/p.rss"]}, start, end, tmp_path, {})
    assert len(r["items"]) == 2 and r["errors"][0].startswith("transcript of 'Retail Sales")
    assert gather.save_transcripts(r, tmp_path) == 0


AUDIO_FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Fed Fears</title><link>https://cnbc/1</link><pubDate>Thu, 17 Dec 2026 20:00:00 +0000</pubDate>
<enclosure url="https://cdn/ep1.mp3?aid=rss" type="audio/mpeg" length="1"/></item>
<item><title>AI Sell-Off</title><link>https://cnbc/2</link><pubDate>Wed, 16 Dec 2026 20:00:00 +0000</pubDate>
<enclosure url="https://cdn/ep2.mp3" type="audio/mpeg" length="1"/></item>
<item><title>Bank Selloff</title><link>https://cnbc/3</link><pubDate>Tue, 15 Dec 2026 20:00:00 +0000</pubDate>
<enclosure url="https://cdn/ep3.mp3" type="audio/mpeg" length="1"/></item>
</channel></rss>"""


def test_audio_feeds_are_transcribed_once_and_cached(tmp_path, monkeypatch):
    fetched, heard = [], []
    monkeypatch.setattr(gather, "fetch",
                        lambda url, timeout=20: fetched.append(url) or (AUDIO_FEED if "feed" in url else b"mp3"))
    monkeypatch.setattr(gather, "transcribe",
                        lambda path: heard.append(path.read_bytes()) or "  The panel   is bearish. ")
    start, end = gather.window(dt.date(2026, 12, 20))
    v = {"name": "CNBC Halftime Report", "group": "TV and podcasts",
         "audio": ["https://x/feed"], "audio_max": 2}

    def run():
        r = gather.gather_voice(v, start, end, tmp_path, {})
        return r, gather.add_audio([r], tmp_path / "audio")
    r, tally = run()
    assert [i.get("transcript") for i in r["items"]] == ["The panel is bearish."] * 2 + [None]
    assert tally["read"] == 2 and tally["cached"] == 0 and len(heard) == 2
    assert not list((tmp_path / "audio").glob("*.audio"))          # audio is not kept
    r, tally = run()
    assert tally["read"] == 0 and tally["cached"] == 2 and len(heard) == 2
    assert fetched.count("https://cdn/ep1.mp3?aid=rss") == 1


def test_episodes_sharing_a_home_page_link_are_not_dropped(tmp_path, monkeypatch):
    """Every CNBC podcast item links to cnbc.com, so the link alone cannot mark a repeat."""
    def feed(*titles):
        items = "".join(
            f"<item><title>{t}</title><link>https://www.cnbc.com</link>"
            f"<pubDate>Thu, 17 Dec 2026 12:00:00 GMT</pubDate><description>d</description>"
            f'<enclosure url="https://cdn/{n}{len(titles)}.mp3" type="audio/mpeg"/></item>'
            for n, t in enumerate(titles))
        return f"<rss><channel>{items}</channel></rss>".encode()
    feeds = {"https://x/street": feed("Squawk on the Street 12/17", "Both feeds"),
             "https://x/pod": feed("Squawk Pod 12/17", "Both feeds")}
    monkeypatch.setattr(gather, "fetch", lambda url, timeout=20: feeds[url])
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "CNBC Squawk", "group": "TV and podcasts",
                             "feeds": ["https://x/street"], "audio": ["https://x/pod"]},
                            start, end, tmp_path, {})
    assert sorted(i["title"] for i in r["items"]) == [
        "Both feeds", "Squawk Pod 12/17", "Squawk on the Street 12/17"]
    assert [i["title"] for i in r["items"] if i.get("listen")] == ["Squawk Pod 12/17"]


def test_missing_whisper_stops_audio_with_a_note(tmp_path, monkeypatch):
    monkeypatch.setattr(gather, "fetch", lambda url, timeout=20: AUDIO_FEED if "feed" in url else b"mp3")

    def no_whisper(path):
        raise ImportError("mlx_whisper")
    monkeypatch.setattr(gather, "transcribe", no_whisper)
    start, end = gather.window(dt.date(2026, 12, 20))
    r = gather.gather_voice({"name": "H", "group": "TV and podcasts", "audio": ["https://x/feed"]},
                            start, end, tmp_path, {})
    tally = gather.add_audio([r], tmp_path / "audio")
    assert "not installed" in tally["stopped"] and tally["read"] == 0
    assert r["status"] == "fetched" and len(r["items"]) == 3      # descriptions still there


def _yt_voice(name, n, **extra):
    items = [{"title": f"v{k}", "link": f"https://www.youtube.com/watch?v={k:011d}", "text": "",
              "date": dt.datetime(2026, 12, 19 - k, tzinfo=dt.timezone.utc)} for k in range(n)]
    return {"name": name, "items": items, "errors": [], **extra}


def test_captions_go_round_the_voices_under_a_ceiling_and_are_cached(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(gather, "captions",
                        lambda vid: asked.append(vid) or (None if vid == "K1".rjust(11, "x") else "Sell the bounce."))
    monkeypatch.setattr(gather.time, "sleep", lambda s: None)
    cache = tmp_path / "captions"

    def voice(tag, n, **extra):
        v = _yt_voice(tag, n, **extra)
        for k, i in enumerate(v["items"]):
            i["link"] = "https://www.youtube.com/watch?v=" + f"{tag}{k}".rjust(11, "x")
        return v

    def voices():
        a, b, pod = voice("K", 5), voice("R", 2), voice("B", 3, captions=False)
        a["items"][2]["link"] = "https://www.youtube.com/shorts/abcdefghijk"
        return a, b, pod

    def ids(*names):
        return [n.rjust(11, "x") for n in names]
    a, b, pod = voices()
    tally = gather.add_captions([a, b, pod], cache, per_voice=3, per_run=4)
    # one each first, then the second ones; the Short is skipped; the ceiling leaves K3 unread
    assert asked == ids("K0", "R0", "K1", "R1")
    assert tally["read"] == 3 and tally["none"] == 1 and tally["skipped"] == 1 and not tally["stopped"]
    (tmp_path / "voices").mkdir()
    assert gather.save_transcripts(a, tmp_path) == 1
    assert "Sell the bounce" in Path(a["items"][0]["transcript_file"]).read_text()
    a, b, pod = voices()                                    # a second run asks only for the new one
    tally = gather.add_captions([a, b, pod], cache, per_voice=3, per_run=4)
    assert asked[4:] == ids("K3") and tally["cached"] == 3 and tally["read"] == 1 and tally["none"] == 1


def test_captions_first_words_put_market_videos_ahead_of_newer_ones():
    v = _yt_voice("Y", 4, captions_first=["stocks", "S&P", "Fed"])
    for i, title in zip(v["items"], ("Sell what you don't wear", "Federal parks, explained",
                                     "Why stocks fell", "S&P 500 outlook")):
        i["title"] = title
    assert [i["title"] for i in gather.captions_queue(v, 3)] == [
        "Why stocks fell", "S&P 500 outlook", "Sell what you don't wear"]
    v["captions_first"] = []
    assert gather.captions_queue(v, 1)[0]["title"] == "Sell what you don't wear"


def test_mainstream_outlets_with_free_audio_are_transcribed():
    voices = {v["name"]: v for v in gather.tomllib.loads(
        gather.SOURCES.read_text(encoding="utf-8"))["voice"]}
    for name in ("Barron's", "Wall Street Journal", "FT Unhedged", "Schwab On Investing",
                 "The Motley Fool", "Reuters markets"):
        assert voices[name].get("audio"), name
        assert not set(voices[name]["audio"]) & set(voices[name].get("feeds", [])), name


def test_a_youtube_block_stops_caption_requests_for_the_whole_run(tmp_path, monkeypatch):
    class IpBlocked(Exception):
        pass

    class Odd(Exception):
        pass
    calls = []

    def fake(vid):
        calls.append(vid)
        raise (Odd() if len(calls) == 1 else IpBlocked())
    monkeypatch.setattr(gather, "captions", fake)
    monkeypatch.setattr(gather.time, "sleep", lambda s: None)
    a, b = _yt_voice("A", 3), _yt_voice("B", 3)
    tally = gather.add_captions([a, b], tmp_path / "c")
    assert len(calls) == 2 and tally["failed"] == 1 and "IpBlocked" in tally["stopped"]
    assert tally["skipped"] == 4 and a["errors"] == ["captions of 'v0': Odd"] and b["errors"] == []


def test_a_missing_captions_package_is_a_note_not_a_crash(tmp_path, monkeypatch):
    def fake(vid):
        raise ImportError("no module")
    monkeypatch.setattr(gather, "captions", fake)
    tally = gather.add_captions([_yt_voice("A", 2)], tmp_path / "c")
    assert tally["read"] == 0 and "not installed" in tally["stopped"]


def _uploads(*titles):
    return [{"title": t, "link": f"https://y/{n}", "host": "Wealthion", "text": "",
             "date": dt.datetime(2026, 12, 15, tzinfo=dt.timezone.utc)}
            for n, t in enumerate(titles)]


def test_guest_spots_match_whole_names_in_titles_only():
    ups = _uploads("Luke Gromen: the dollar endgame", "GROMEN on gold", "Gromenator clips",
                   "Markets wrap")
    ups[3]["text"] = "Past guests include Luke Gromen"   # descriptions are not matched
    hits = gather.guest_spots(["Luke Gromen", "Gromen"], ups, set())
    assert [h["title"] for h in hits] == ["[guest on Wealthion] Luke Gromen: the dollar endgame",
                                          "[guest on Wealthion] GROMEN on gold"]
    assert ups[0]["title"] == "Luke Gromen: the dollar endgame"   # shared list untouched


def test_guest_spots_skip_shorts_and_a_shows_repeat_upload():
    ups = _uploads("Lyn Alden: #563", "Lyn Alden on debt", "Lyn Alden:  #563!", "Lyn Alden: #563")
    ups[1]["link"] = "https://www.youtube.com/shorts/abc"
    ups[3]["host"] = "MacroVoices"                      # another show, same title: kept
    hits = gather.guest_spots(["Lyn Alden"], ups, set())
    assert [h["link"] for h in hits] == ["https://y/0", "https://y/3"]


def test_a_guest_voice_gets_host_uploads_once_and_counts_as_fetched(tmp_path):
    start, end = gather.window(dt.date(2026, 12, 20))
    ups = _uploads("Lyn Alden on fiscal dominance", "Michael Howell: liquidity peak")
    v = {"name": "Lyn Alden", "group": "YouTube", "guest": ["Lyn Alden"], "search": "x"}
    r = gather.gather_voice(v, start, end, tmp_path, {}, ups)
    assert r["status"] == "fetched" and len(r["items"]) == 1
    assert r["items"][0]["title"].startswith("[guest on Wealthion] Lyn Alden")
    assert gather.guest_spots(["Lyn Alden"], ups, {"https://y/0"}) == []   # already held
    assert gather.gather_voice(v, start, end, tmp_path, {})["status"] == "manual"


def test_host_feeds_are_read_once_and_a_dead_host_is_a_note(monkeypatch):
    feed = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Mike Howell returns'
            b'</title><link href="https://y/9"/><published>2026-12-15T10:00:00+00:00'
            b"</published></entry></feed>")
    calls = []

    def fake(url, timeout=20):
        calls.append(url)
        if "bad" in url:
            raise OSError("gone")
        return feed
    monkeypatch.setattr(gather, "fetch", fake)
    start, end = gather.window(dt.date(2026, 12, 20))
    hosts = [{"name": "Good", "youtube": "UC" + "g" * 22}, {"name": "Bad", "youtube": "UCbad" + "b" * 19}]
    items, errors = gather.host_uploads(hosts, start, end, {})
    assert len(calls) == 2 and [i["host"] for i in items] == ["Good"]
    assert len(errors) == 1 and errors[0].startswith("guest host Bad")


def test_the_guest_hosts_in_the_source_list_are_channel_ids():
    config = check.tomllib.loads(check.SOURCES.read_text(encoding="utf-8"))
    hosts = config["guests"]["hosts"]
    assert len({h["youtube"] for h in hosts}) == len(hosts) >= 20
    assert all(h["name"] and re.fullmatch(r"UC[\w-]{22}", h["youtube"]) for h in hosts)
    assert {v["name"] for v in config["voice"] if v.get("guest")} == {
        "Lyn Alden", "Michael Howell", "Luke Gromen", "Gareth Soloway"}


def test_a_written_agreement_level_must_match_the_rows(tmp_path):
    rows = [{"source": f"S{i}", "group": "Newsletters", "asset": "Gold", "stance": v}
            for i, v in enumerate([1, 1, 1, 1, 1, -1, 0])]   # 71% bullish: High
    sb = {"columns": ["Asset", "Agreement"], "rows": [["Gold", "Medium"]],
          "row_assets": ["Gold"], "camp_groups": {"Newsletters": "Newsletters"}}
    errors, _ = check.check(_week(tmp_path, stances=rows, scoreboard=sb), {})
    assert any("71% of 7 sources is High" in e for e in errors)


def test_a_scored_asset_without_a_row_and_missing_tiles_warn(tmp_path):
    sb = {"columns": ["Asset"], "rows": [["Oil"]], "row_assets": ["Oil"], "camp_groups": {}}
    errors, warnings = check.check(_week(tmp_path, scoreboard=sb), VOICES)
    assert not errors
    assert any("Gold is scored but has no written row" in w for w in warnings)
    assert any("beside" in w for w in warnings)


def test_malformed_tiles_and_links_are_errors(tmp_path):
    errors, _ = check.check(_week(tmp_path, beside={"tiles": [{"name": "x"}]},
                                  source_links={"A": "http://a"}), VOICES)
    assert any("beside.tiles" in e for e in errors) and any("source_links" in e for e in errors)


def test_every_voice_has_a_public_url():
    assert all(v.get("url", "").startswith("https://") for v in check.registry().values())


STORY = {"id": "hawkish-fed", "title": "Hawkish Fed", "theme": "Fed and rates",
         "mood": "fear", "voices": 12, "of": 40}
KNOWN = {"hawkish-fed": {"id": "hawkish-fed", "theme": "Fed and rates"}}


def test_a_story_must_reuse_a_listed_id_and_its_theme(tmp_path):
    assert check.check(_week(tmp_path, stories=[STORY]), VOICES, KNOWN)[0] == []
    new = dict(STORY, id="fed-is-hawkish")
    moved = dict(STORY, theme="Inflation")
    errors, _ = check.check(_week(tmp_path, stories=[new, moved]), VOICES, KNOWN)
    text = " | ".join(errors)
    assert "not in config/consensus_stories.toml" in text and "the story list says" in text


def test_malformed_stories_are_errors_and_thin_ones_warn(tmp_path):
    bad = [dict(STORY, id="Hawkish Fed"), dict(STORY, mood="angry"), dict(STORY, voices=41),
           dict(STORY), {"id": "x"}]
    errors, _ = check.check(_week(tmp_path, stories=bad), VOICES, KNOWN)
    text = " | ".join(errors)
    for part in ("lower-case slug", "mood 'angry'", "voices 41", "listed twice", "needs id"):
        assert part in text
    _, warnings = check.check(_week(tmp_path, stories=[dict(STORY, voices=2)]), VOICES, KNOWN)
    assert any("only 2 voices" in w for w in warnings)
    _, warnings = check.check(_week(tmp_path), VOICES, KNOWN)
    assert any("no `stories`" in w for w in warnings)


def test_every_listed_story_has_a_known_theme_and_a_slug_id():
    import consensus_timeline as tl
    known = check.story_registry()
    assert known
    for sid, s in known.items():
        assert check.SLUG_RE.match(sid) and s["theme"] in tl.THEME_ORDER and s["about"]


def test_basis_takes_only_headlines(tmp_path):
    rows = [{"source": "A", "group": "Newsletters", "asset": "Gold", "stance": -1,
             "basis": "headlines"},
            {"source": "B", "group": "Newsletters", "asset": "Gold", "stance": -1,
             "basis": "guess"}]
    errors, _ = check.check(_week(tmp_path, stances=rows, scoreboard=None), VOICES)
    assert len([e for e in errors if "basis" in e]) == 1


def test_the_retail_summary_comes_from_the_store_before_the_vps(tmp_path, monkeypatch):
    week = dt.date(2026, 12, 20)
    weekly = tmp_path / "social" / "retail_social" / "weekly"
    weekly.mkdir(parents=True)
    (weekly / "2026-12-20.json").write_text('{"stances": []}', encoding="utf-8")
    monkeypatch.setattr(gather.subprocess, "run", lambda *a, **k: pytest.fail("ssh used"))
    data, status = gather.retail_summary("root@vps", week, tmp_path)
    assert data == {"stances": []} and status.startswith("ok")
    data, status = gather.retail_summary(None, dt.date(2026, 12, 27), tmp_path)
    assert data is None and "skipped" in status


def test_local_files_can_sit_beside_the_paid_folder(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "consensus_gather", SCRIPTS / "consensus_gather.py")
    gather = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gather)
    paid = tmp_path / "trading-stuff"
    (paid / "amfx").mkdir(parents=True)
    (paid / "amfx" / "a.pdf").write_text("x")
    (tmp_path / "AMFX Top eight 17DEC26.pdf").write_text("x")
    (tmp_path / "other.pdf").write_text("x")
    found = gather.local_files(paid, gather.LOCAL_SOURCES["amfx"])
    assert sorted(p.name for p in found) == ["AMFX Top eight 17DEC26.pdf", "a.pdf"]
    assert gather.local_files(tmp_path / "missing", "x/*.pdf") == []


def test_around_the_horn_is_read_from_the_deck_and_the_transcript(tmp_path):
    paid = tmp_path / "trading-stuff"
    for sub in ("decks", "transcripts"):
        (paid / "42Macro" / sub / "ath").mkdir(parents=True)
        (paid / "42Macro" / sub / "ath" / "a.pdf").write_text("x")
    found = gather.local_files(paid, gather.LOCAL_SOURCES["42macro_ath"])
    assert sorted(p.parent.parent.name for p in found) == ["decks", "transcripts"]


def test_a_second_name_for_an_asset_and_a_long_landing_cell_are_warned(tmp_path):
    long = "x" * (check.MAX_CELL + 1)
    p = _week(tmp_path, herd_trader={"table": {"columns": ["Position", "Why"],
                                               "rows": [["🔴 US stocks", long]]}})
    _, warnings = check.check(p, VOICES)
    assert any('"US stocks" should be written "US equities"' in w for w in warnings)
    assert any("herd_trader: a table cell runs to" in w for w in warnings)


def _midweek(tmp_path, **kw):
    """A midweek check two days after `_week`'s Sunday, in a consensus/midweek folder."""
    week = _week(tmp_path)
    doc = {"schema": 1, "date": "2026-12-29", "since": "2026-12-27", "period": "Dec 28–29",
           "summary": "Gold bulls took over.", "read": 3, "of": 3,
           "changes": [{"asset": "Gold", "was": "🔴 Bearish", "now": "🟢 Bullish",
                        "why": "A and B turned"}]}
    doc.update(kw)
    (week.parent / "midweek").mkdir(exist_ok=True)
    p = week.parent / "midweek" / f"{doc['date']}.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def test_a_clean_midweek_check_passes_and_a_quiet_one_too(tmp_path):
    assert check.check_midweek(_midweek(tmp_path)) == ([], [])
    assert check.check_midweek(_midweek(tmp_path, changes=[])) == ([], [])


def test_a_midweek_check_must_quote_sunday_and_name_scored_assets(tmp_path):
    errors, _ = check.check_midweek(_midweek(tmp_path, changes=[
        {"asset": "Gold", "was": "🟢 Bullish", "now": "🔴 Bearish", "why": "x"},
        {"asset": "Oil", "was": "🟢 Bullish", "now": "Split", "why": "x"}]))
    assert any("Sunday's call was" in e for e in errors)
    assert any("Oil was not scored" in e for e in errors)


def test_a_midweek_check_needs_a_week_to_follow_and_a_real_change(tmp_path):
    errors, _ = check.check_midweek(_midweek(tmp_path, since="2026-12-20"))
    assert any("no such week file" in e for e in errors)
    errors, _ = check.check_midweek(_midweek(tmp_path, date="2027-01-05"))
    assert any("1 to 6 days" in e for e in errors)
    _, warnings = check.check_midweek(_midweek(tmp_path, changes=[
        {"asset": "Gold", "was": "🔴 Bearish", "now": "🔴 Lean bearish", "why": "x"}]))
    assert any("not a change of direction" in w for w in warnings)


def test_the_midweek_window_starts_after_sunday_and_its_folder_reaches_sunday(tmp_path):
    since, start, end = gather.midweek_window(dt.date(2026, 12, 23))
    assert since == dt.date(2026, 12, 20) and start.date() == since and end.date() == dt.date(2026, 12, 24)
    (tmp_path / "midweek-2026-12-23").mkdir()
    (tmp_path / "midweek-2026-12-23" / "INDEX.md").write_text("x")
    (tmp_path / "midweek-2026-12-16").mkdir()
    (tmp_path / "midweek-2026-12-16" / "INDEX.md").write_text("x")
    found = gather.midweek_captures(tmp_path, dt.date(2026, 12, 27))
    assert [p.name for p in found] == ["midweek-2026-12-23"]


def test_survey_numbers_belong_on_the_surveys_page_not_in_the_tiles(tmp_path):
    p = _week(tmp_path, beside={"tiles": [
        {"name": "Retail surveys (AAII)", "read": "Neutral", "note": "Bulls 41.5%"},
        {"name": "Active managers (NAAIM)", "read": "Light", "note": "Exposure 57.3"}]})
    _, warnings = check.check(p, VOICES)
    assert any("ONE tile" in w for w in warnings)
    p = _week(tmp_path, beside={"tiles": [
        {"name": "Investor surveys (AAII and NAAIM)", "read": "Neutral", "note": "Average.",
         "link": {"label": "Surveys", "url": "http://insecure.example"}}]})
    errors, warnings = check.check(p, VOICES)
    assert any("https url" in e for e in errors) and not any("ONE tile" in w for w in warnings)


def test_prices_table_never_stops_the_gather(tmp_path, monkeypatch):
    """The closes for the numbers table come from the marketdata store. A machine without
    the store (CI, a fresh checkout) gets a note telling the scorer where to read them
    instead, not a crash and not an empty table that looks like a week with no prices."""
    monkeypatch.setenv("MARKETDATA_STORE", str(tmp_path))
    out = gather.prices(tmp_path, dt.date(2026, 12, 20))
    assert out.startswith("# Closes for the week ending 2026-12-20")
    assert "TradingView" in out
    assert "| SPY |" not in out          # nothing to print from an empty store


def test_the_midweek_retail_read_is_summarized_from_the_stores_synced_tables(tmp_path, monkeypatch):
    """Once the collector runs on the Windows box the VPS has no fresh rows, so the week
    so far is worked out on the Mac from the CSV tables the store's sync delivers. The
    VPS is not asked when they are there, and a copy that lags is called stale."""
    import retail_social as rs
    con = rs.connect(":memory:")
    for day in ("2026-12-21", "2026-12-22"):
        rs.store_ape(con, day, "wallstreetbets",
                     [{"ticker": "NVDA", "name": "NVIDIA", "rank": 1, "mentions": 50, "upvotes": 9}],
                     day + "T23:50:00Z")
    rs.store_st(con, "NVDA", [{"id": 1, "created_at": "2026-12-22T15:00:00Z",
                               "entities": {"sentiment": {"basic": "Bullish"}}},
                              {"id": 2, "created_at": "2026-12-22T16:00:00Z"}], "2026-12-22")
    folder = tmp_path / "social" / "retail_social"
    rs.export(con, folder)
    monkeypatch.setattr(gather.subprocess, "run", lambda *a, **k: pytest.fail("ssh used"))

    data, status = gather.retail_summary("root@vps", dt.date(2026, 12, 23), tmp_path, live=True)
    assert status.startswith("ok (summarized from") and "STALE" not in status
    assert data["coverage"]["reddit_mentions"] == 100 and data["coverage"]["reddit_days"] == 2
    assert data == rs.summarize(con, dt.date(2026, 12, 23))      # same answer as the box

    _, status = gather.retail_summary("root@vps", dt.date(2026, 12, 25), tmp_path, live=True)
    assert "STALE" in status and "Reddit 2026-12-22" in status

    data, status = gather.retail_summary(None, dt.date(2026, 12, 23), tmp_path / "empty", live=True)
    assert data is None and "skipped" in status


def test_the_daily_media_collector_fills_the_store_and_the_gatherer_reads_it(tmp_path, monkeypatch):
    media_cli = _load("consensus_media")
    g = media_cli.g            # the collector's own import of the gatherer
    store = tmp_path / "store"
    monkeypatch.setattr(g, "fetch",
                        lambda url, timeout=20: AUDIO_FEED if url.endswith("feed") else b"mp3")
    heard = []
    monkeypatch.setattr(g, "transcribe", lambda path: heard.append(1) or "Buy the dip, says the panel.")
    monkeypatch.setattr(g, "SOURCES", tmp_path / "sources.toml")
    (tmp_path / "sources.toml").write_text(
        '[[voice]]\nname = "Halftime"\ngroup = "TV and podcasts"\naudio = ["https://x/feed"]\n'
        '[[voice]]\nname = "Wolf"\ngroup = "Newsletters"\nfeeds = ["https://x/news"]\n')

    class Now(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 18, 7, tzinfo=tz)
    monkeypatch.setattr(media_cli.dt, "datetime", Now)
    assert media_cli.main(["--store", str(store), "collect", "--no-captions", "--max-audio", "2"]) == 0
    folder = store / "social" / "consensus_media"
    assert len(list((folder / "audio").glob("*.txt"))) == 2 and len(heard) == 2
    index = (folder / "index.tsv").read_text().splitlines()
    assert len(index) == 2 and "\tHalftime\t2026-12-15\tBank Selloff\t" in index[0]   # oldest first
    assert media_cli.main(["--store", str(store), "collect", "--no-captions", "--max-audio", "2"]) == 0
    assert len(heard) == 3 and len((folder / "index.tsv").read_text().splitlines()) == 3

    # the Mac's gatherer finds all three in the store and transcribes nothing itself
    start, end = g.window(dt.date(2026, 12, 20))
    r = g.gather_voice({"name": "Halftime", "group": "TV and podcasts", "audio": ["https://x/feed"]},
                            start, end, tmp_path, {})
    tally = g.add_audio([r], tmp_path / "mac-cache", also=[folder / "audio"])
    assert tally["cached"] == 3 and tally["read"] == 0 and len(heard) == 3
    assert not (tmp_path / "mac-cache").exists()


def _ags(**kw):
    a = {"usda": {"date": "2026-12-10", "next": "2027-01-12"},
         "funds_date": "2026-12-23", "funds_prev": "2026-12-16",
         "crops": [{"crop": "Corn", "usda": "Stocks up.",
                    "analysts": [{"name": "Karen Braun", "lean": "bullish", "view": "Sees upside."}],
                    "funds": {"net": -5, "change": -1, "low": -9, "high": 9}}]}
    a.update(kw)
    return a


def test_a_clean_ags_section_passes_and_a_missing_one_warns(tmp_path):
    errors, warnings = check.check(_week(tmp_path, ags=_ags()), VOICES)
    assert not errors and not any("ags" in w for w in warnings)
    assert any("no `ags`" in w for w in check.check(_week(tmp_path), VOICES)[1])


def test_ags_numbers_and_dates_must_hold_together(tmp_path):
    def errs(**kw):
        return " ".join(check.check(_week(tmp_path, ags=_ags(**kw)), VOICES)[0])
    crop = _ags()["crops"][0]
    assert "outside its own range" in errs(crops=[dict(crop, funds=dict(crop["funds"], net=10))])
    assert "whole numbers" in errs(crops=[dict(crop, funds={"net": "5"})])
    assert "needs crop" in errs(crops=[dict(crop, analysts=None)])
    assert not errs(crops=[dict(crop, analysts=[])])     # nobody had a view: fine
    who = crop["analysts"][0]
    assert "lean one of" in errs(crops=[dict(crop, analysts=[dict(who, lean="up")])])
    assert "listed twice" in errs(crops=[dict(crop, analysts=[who, who])])
    assert "is an [[ags]] source" in errs(crops=[dict(crop, analysts=[dict(who, name="Someone")])])
    assert not errs(crops=[dict(crop, analysts=[dict(who, name="Someone", show="Commodity Week")])])
    assert "after the week" in errs(funds_date="2026-12-30", funds_prev="2026-12-23")
    assert "weekly report before" in errs(funds_prev="2026-12-21")
    late = check.check(_week(tmp_path, ags=_ags(usda={"date": "2026-11-10",
                                                      "next": "2026-12-10"})), VOICES)[1]
    assert any("still shows" in w for w in late)


def test_a_grain_analyst_is_never_a_stance_row(tmp_path):
    crop = _ags()["crops"][0]
    guest = {"name": "A Guest", "show": "Commodity Week", "lean": "bearish", "view": "Lower."}
    p = _week(tmp_path, ags=_ags(crops=[dict(crop, analysts=[guest])]), stances=[
        {"source": s, "group": "Newsletters", "asset": "Corn", "stance": 1}
        for s in ("Joe Vaclavik", "A Guest")])
    errors = check.check(p, VOICES)[0]
    assert {"stances: %s belongs in `ags`, beside the score, not in it" % s
            for s in ("Joe Vaclavik", "A Guest")} <= set(errors)


def test_ag_podcasts_are_read_with_transcripts_but_are_not_voices(tmp_path, monkeypatch):
    feed = (b'<rss xmlns:podcast="https://podcastindex.org/namespace/1.0"><channel><item>'
            b"<title>Corn talk</title><pubDate>Fri, 25 Dec 2026 11:00:00 +0000</pubDate>"
            b'<podcast:transcript url="https://x/t.vtt" type="text/vtt"/></item></channel></rss>')
    pages = {"https://x/feed": feed, "https://x/t.vtt": b"WEBVTT\n\nCorn looks heavy."}
    monkeypatch.setattr(gather, "fetch", lambda url, timeout=0: pages[url])
    config = {"ags": [{"name": "Joe V", "podcasts": ["https://x/feed"], "note": "n"},
                      {"name": "USDA", "note": "n"}]}
    start, end = gather.window(dt.date(2026, 12, 27))
    read = gather.ag_podcasts(config, start, end, tmp_path)
    assert list(read) == ["Joe V"] and "1 episodes, 1 with transcripts" in read["Joe V"]
    assert "Corn looks heavy." in next((tmp_path / "voices" / "joe-v").glob("*.txt")).read_text()
    assert "voices/joe-v.md" in gather.ags(tmp_path, dt.date(2026, 12, 27), config, read)
    names = {v["name"] for v in check.registry().values()}
    assert check.ag_names() and not check.ag_names() & names


def _fake_cot(monkeypatch, frames):
    import types
    mod = types.ModuleType("cotdata")
    mod.get_cot = lambda sym, report, combined, cadence: frames[sym]
    monkeypatch.setitem(sys.modules, "cotdata", mod)


def test_fund_positioning_uses_only_reports_out_by_the_sunday(tmp_path, monkeypatch):
    import pandas as pd
    idx = pd.to_datetime(["2026-12-08", "2026-12-16", "2026-12-23", "2026-12-26"])
    df = pd.DataFrame({"M_Money_Positions_Long_All": [10, 20, 30, 99],
                       "M_Money_Positions_Short_All": [40, 25, 80, 0]}, index=idx)
    _fake_cot(monkeypatch, {"ZC": df, "ZS": df, "ZW": df})
    got = gather.ag_funds(tmp_path, dt.date(2026, 12, 27))
    assert (got["funds_date"], got["funds_prev"]) == ("2026-12-23", "2026-12-16")
    assert got["crops"][0] == {"crop": "Corn", "funds": {
        "net": -50, "change": -45, "low": -50, "high": -5}}
    _fake_cot(monkeypatch, {"ZC": df, "ZS": df, "ZW": df.iloc[:2]})   # a half-synced store
    note = gather.ags(tmp_path, dt.date(2026, 12, 27), {"ags": [{"name": "USDA", "note": "n"}]})
    assert "NOT READ" in note and "different reports" in note and "- USDA: n" in note


@pytest.mark.parametrize("day, dates, newest, before", [
    # a normal Sunday: Friday's Wednesday-dated report is out, the Mondays are left out
    ("2026-12-20", ["12-08", "12-14", "12-16"], "12-16", "12-08"),
    ("2026-12-27", ["12-08", "12-14", "12-16", "12-21", "12-23"], "12-23", "12-16"),
    # Christmas week: no Dec 23 report by Sunday, so Monday against the Monday before
    ("2026-12-27", ["12-08", "12-14", "12-16", "12-21"], "12-21", "12-14"),
    # no Monday a week earlier: the last weekly report at least five days older
    ("2026-12-27", ["12-08", "12-16", "12-21"], "12-21", "12-16"),
    # the first snapshot is six days after the last weekly report
    ("2026-12-16", ["12-01", "12-08", "12-14"], "12-14", "12-08"),
    # Monday's report is not out until Wednesday
    ("2026-12-22", ["12-08", "12-14", "12-16", "12-21"], "12-16", "12-08"),
    # before the CFTC went to two a week, a Monday date was a holiday week's only report
    ("2026-12-11", ["11-24", "11-30", "12-08"], "12-08", "11-30"),
])
def test_a_monday_report_stands_in_only_when_no_weekly_one_is_newer(day, dates, newest, before):
    d = lambda s: dt.date.fromisoformat(f"2026-{s}")   # noqa: E731
    reports, prev = gather.cot_reports(map(d, dates), dt.date.fromisoformat(day))
    assert (reports[-1], prev) == (d(newest), d(before))
    # at most one Monday snapshot, on the end: the range stays one reading a week
    assert not [x for x in reports[:-1] if x >= gather.SEMIWEEKLY_FROM and x.weekday() == 0]


def test_fund_positioning_falls_back_to_monday_in_a_holiday_week(tmp_path, monkeypatch):
    import pandas as pd
    idx = pd.to_datetime(["2026-12-08", "2026-12-14", "2026-12-16", "2026-12-21"])
    df = pd.DataFrame({"M_Money_Positions_Long_All": [10, 5, 20, 30],
                       "M_Money_Positions_Short_All": [40, 95, 25, 80]}, index=idx)
    _fake_cot(monkeypatch, {"ZC": df, "ZS": df, "ZW": df})
    got = gather.ag_funds(tmp_path, dt.date(2026, 12, 27))
    assert (got["funds_date"], got["funds_prev"]) == ("2026-12-21", "2026-12-14")
    # the change is Monday to Monday; the older Monday's -90 stays out of the range
    assert got["crops"][0]["funds"] == {"net": -50, "change": 40, "low": -50, "high": -5}


def test_dollar_index_positioning_skips_monday_snapshots_and_unpublished_reports():
    def row(date, net):
        return {"report_date_as_yyyy_mm_dd": f"{date}T00:00:00.000",
                "noncomm_positions_long_all": str(100 + net), "noncomm_positions_short_all": "100"}
    rows = [row("2026-12-23", 99), row("2026-12-21", 80), row("2026-12-16", 40),
            row("2026-12-14", 70), row("2026-12-08", 10), row("2026-12-01", 50)]
    assert gather.dollar_cot(rows, dt.date(2026, 12, 25)) == {
        "date": "2026-12-23", "net": 99, "low": 10, "high": 99, "pct": 100}
    # Dec 23 is not out yet, so Monday's report stands in; the older Monday (70) does not count
    assert gather.dollar_cot(rows, dt.date(2026, 12, 24)) == {
        "date": "2026-12-21", "net": 80, "low": 10, "high": 80, "pct": 100}
    assert gather.dollar_cot(rows, dt.date(2026, 12, 20)) == {
        "date": "2026-12-16", "net": 40, "low": 10, "high": 50, "pct": 50}
    with pytest.raises(ValueError):
        gather.dollar_cot(rows[:1], dt.date(2026, 12, 24))
