"""Gather the week's raw inputs for the consensus snapshot into one folder.

The weekly job (.claude/skills/consensus-weekly/SKILL.md) runs this first, on Matt's Mac,
then reads what it wrote, does the browser-only reads, scores every voice and writes
consensus/<week>.json. This script does the mechanical part only: no judgement, no
scores, nothing committed. Stdlib, plus pandas/pyarrow for the survey store (skipped
with a note when either is missing).

What it collects, per voice in config/consensus_sources.toml:

- feeds:   RSS/Atom items dated inside the week (title, date, link, a plain-text excerpt)
- youtube: the channel's latest uploads inside the week (title, date, link, description)
- local:   paths of the paid files on the Mac that are new this week (42 Macro, Howell);
           the job reads them itself, nothing is copied
- retail_social: the collector's weekly summary, from the marketdata store's
  social/retail_social/weekly/ (the Windows producer writes it; the store sync brings it
  to the Mac), or over ssh from the VPS while the old collector is still the one running

plus the AAII and NAAIM readings and Helene Meisler's Saturday poll from the marketdata store and the previous week's
snapshot. Voices with `browser`, `mail` or `search` entries are listed as to-dos for the job.

Output, in OUT (default ~/.cache/consensus-weekly/<week>/, outside the public repo):

    manifest.json      every voice: status, item count, files, to-dos
    INDEX.md           the same as a checklist the job works down
    voices/<slug>.md   one file per voice with its items
    surveys.md         AAII and NAAIM, last six readings, and Meisler's Saturday poll
    prices.md          the week's closes from the marketdata store, for the numbers table
    ags.md             fund positioning in corn, soybeans and wheat, and what to read for
                       the rest of the Ags section
    outlook.md         speculators' dollar index position, for the year-ahead page
    retail_social.json the collector's weekly summary, when found

Usage, from the repo root:

    .venv/bin/python scripts/consensus_gather.py                 # this week (the Sunday on or before today)
    .venv/bin/python scripts/consensus_gather.py --week 2026-12-23 --vps root@my-vps

Environment (flags win): CONSENSUS_VPS (ssh fallback for the retail summary when the store
has no file for the week; unset skips it), CONSENSUS_PAID_DIR (default ~/Downloads/trading-stuff), MARKETDATA_STORE (default
~/code/marketdata_store), CONSENSUS_GATHER_OUT (default ~/.cache/consensus-weekly).
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import textwrap
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 (CI's oldest): pytest's own dependency
    import tomli as tomllib

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "config" / "consensus_sources.toml"
WEEKS_DIR = REPO / "consensus"
UA = "Mozilla/5.0 (Macintosh; consensus-weekly/1.0; personal research)"
EXCERPT = 1500  # characters of each item's text kept

#: Paid files on the Mac, relative to the paid-reports folder. A file counts when it was
#: modified inside the gather window (the week plus LOCAL_SLACK days before it).
LOCAL_SOURCES = {
    # 42 Macro's weekly Around the Horn. The slide deck is out by Saturday; the transcript of
    # the same show is not published until Monday, so a Sunday run has only the deck.
    "42macro_ath": ("42Macro/decks/ath/*.pdf", "42Macro/transcripts/ath/*.pdf"),
    "42macro_msr": "42Macro/transcripts/msr/*",       # Macro Scouting Report
    "howell": "Howell/*.pdf",                         # CrossBorder Global Liquidity Watch
    # Brent Donnelly's am/FX (Spectra Markets). Matt saves the emailed PDFs straight into
    # ~/Downloads as "AMFX <title> <DDMONYY>.pdf"; an amfx/ folder beside the others works too.
    "amfx": ("amfx/*.pdf", "../AMFX*.pdf"),
}
LOCAL_SLACK = 3
#: YouTube's channel feed returns only the newest 15 uploads; a busy channel's week can
#: start before the oldest of them, which the gatherer flags as a to-do.
YT_FEED_CAP = 15

ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"
PODCAST = "{https://podcastindex.org/namespace/1.0}"
TRANSCRIPT_CAP = 250_000  # characters of one episode transcript kept (an hour is ~60,000)
YT = "{http://www.youtube.com/xml/schemas/2015}"


# --- the week -------------------------------------------------------------------

def week_of(day: dt.date) -> dt.date:
    """The snapshot's week-end date: the Sunday on or before `day`.

    A catch-up run on Monday through Saturday still files under the Sunday just gone,
    so a late run never invents a new week."""
    return day - dt.timedelta(days=(day.weekday() - 6) % 7)


def window(week: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Monday through the end of the week-end Sunday (UTC), plus a day's grace on each
    side for time zones and late-dated feeds."""
    start = dt.datetime.combine(week - dt.timedelta(days=7), dt.time(), dt.timezone.utc)
    end = dt.datetime.combine(week + dt.timedelta(days=1), dt.time(23, 59), dt.timezone.utc)
    return start, end


def midweek_window(day: dt.date) -> tuple[dt.date, dt.datetime, dt.datetime]:
    """(since, start, end) for a midweek check run on `day`: the Sunday it follows, then
    that Sunday's end through the end of `day` (UTC, with the same day of grace at the
    far end). It starts at 7 AM ET on Sunday, before the weekly 2 PM run, so nothing posted around it
    is lost."""
    since = week_of(day)
    start = dt.datetime.combine(since, dt.time(12), dt.timezone.utc)
    end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(23, 59), dt.timezone.utc)
    return since, start, end


def midweek_captures(root: Path, week: dt.date) -> list[Path]:
    """Midweek gather folders that fall inside the week ending `week`: the headlines the
    short feeds (Bloomberg, Yahoo, a busy YouTube channel) have dropped by Sunday."""
    found = []
    for p in sorted(root.glob("midweek-*")):
        try:
            day = dt.date.fromisoformat(p.name[len("midweek-"):])
        except ValueError:
            continue
        if week - dt.timedelta(days=6) <= day <= week and (p / "INDEX.md").is_file():
            found.append(p)
    return found


# --- fetching and parsing feeds -----------------------------------------------------

def fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def plain(text: str | None, limit: int = EXCERPT) -> str:
    """HTML to a single line of plain text, cut at `limit` characters."""
    if not text:
        return ""
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", html.unescape(t)).strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + " …"


def parse_date(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    text = text.strip()
    try:
        d = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        d = None
    if d is None:
        try:
            d = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def parse_feed(data: bytes) -> list[dict]:
    """RSS 2.0 or Atom (YouTube's channel feed included) to a list of
    {title, date, link, text}, newest first. Unparseable entries are dropped."""
    root = ET.fromstring(data)
    items = []
    if root.tag == f"{ATOM}feed":
        for e in root.findall(f"{ATOM}entry"):
            link = e.find(f"{ATOM}link")
            desc = e.find(f"{MEDIA}group/{MEDIA}description")
            summ = e.find(f"{ATOM}summary") if desc is None else desc
            content = e.find(f"{ATOM}content")
            items.append({
                "title": (e.findtext(f"{ATOM}title") or "").strip(),
                "date": parse_date(e.findtext(f"{ATOM}published") or e.findtext(f"{ATOM}updated")),
                "link": link.get("href") if link is not None else "",
                "text": plain((summ.text if summ is not None else None)
                              or (content.text if content is not None else None)),
            })
    else:
        for e in root.iter("item"):
            content = e.find("{http://purl.org/rss/1.0/modules/content/}encoded")
            items.append({
                "title": (e.findtext("title") or "").strip(),
                "date": parse_date(e.findtext("pubDate") or e.findtext("{http://purl.org/dc/elements/1.1/}date")),
                "link": (e.findtext("link") or "").strip(),
                "text": plain((content.text if content is not None else None)
                              or e.findtext("description")
                              or e.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}summary")),
            })
            scripts = {t.get("type", ""): t.get("url") for t in e.findall(f"{PODCAST}transcript")
                       if t.get("url")}
            if scripts:
                items[-1]["transcripts"] = scripts
            sound = e.find("enclosure")
            if sound is not None and sound.get("url") and "audio" in (sound.get("type") or "audio"):
                items[-1]["audio"] = sound.get("url")
    items = [i for i in items if i["date"] is not None]
    return sorted(items, key=lambda i: i["date"], reverse=True)


TRANSCRIPT_TYPES = ("text/plain", "text/vtt", "application/srt", "application/x-subrip")
CUE_RE = re.compile(r"^\s*(\d+|WEBVTT.*|NOTE\b.*|[\d:.,]+\s*-->.*)\s*$")
STAMP_RE = re.compile(r"^\s*[\[(]?\d{1,2}:\d{2}(:\d{2})?([.,]\d+)?[\])]?\s*[-:]?\s*")


def transcript_text(data: bytes, limit: int = TRANSCRIPT_CAP) -> str:
    """A podcast transcript (plain text, WebVTT or SubRip) as plain paragraphs: cue
    numbers, timing lines and leading time stamps dropped, cut at `limit` characters."""
    lines = []
    for raw in data.decode("utf-8", "replace").splitlines():
        if CUE_RE.match(raw):
            continue
        line = STAMP_RE.sub("", html.unescape(re.sub(r"<[^>]+>", "", raw))).strip()
        if line and (not lines or line != lines[-1]):
            lines.append(line)
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …[cut]"


def fetch_transcript(item: dict) -> str | None:
    """The episode's transcript from its feed's `podcast:transcript` links, plain text
    preferred. None when the feed lists none; raises when the download fails."""
    urls = item.get("transcripts") or {}
    for kind in TRANSCRIPT_TYPES:
        if urls.get(kind):
            return transcript_text(fetch(urls[kind], timeout=30)) or None
    return None


VIDEO_RE = re.compile(r"youtube\.com/watch\?v=([\w-]{11})")
# YouTube blocks an address that asks for captions too fast or too often (the Mac was
# refused for hours after ~45 requests in a few minutes on Dec 20, 2026). So: few videos
# per voice, a ceiling per run, a pause between requests, and a cache so that the
# Wednesday and Sunday runs never ask for the same video twice.
CAPTIONS_PER_VOICE = 3     # newest long-form videos per voice that get their captions read
CAPTIONS_PER_RUN = 45      # requests to YouTube in one run, all voices together
CAPTIONS_PAUSE = 4.0       # seconds between requests


def captions(video_id: str) -> str | None:
    """A YouTube video's English captions (the uploader's, else auto-generated) as plain
    paragraphs. None when the video has none; raises ImportError when the optional
    youtube-transcript-api package is missing, and the library's own errors otherwise."""
    from youtube_transcript_api import NoTranscriptFound, TranscriptsDisabled, YouTubeTranscriptApi
    try:
        got = YouTubeTranscriptApi().fetch(video_id, languages=("en", "en-US", "en-GB"))
    except (NoTranscriptFound, TranscriptsDisabled):
        return None
    words = " ".join(html.unescape(s.text).replace("\n", " ").strip() for s in got)
    words = re.sub(r"\s+", " ", re.sub(r"\[[^\]]{1,20}\]", " ", words)).strip()  # [Music]
    if len(words) > TRANSCRIPT_CAP:
        words = words[:TRANSCRIPT_CAP].rsplit(" ", 1)[0] + " …[cut]"
    return textwrap.fill(words, 100) or None


def captions_queue(r: dict, per_voice: int) -> list[dict]:
    """The videos of one voice to ask captions for: the newest `per_voice`, after moving
    the ones whose title has a `captions_first` word (whole words, any case) to the front."""
    todo = [i for i in r["items"] if VIDEO_RE.search(i["link"]) and not i.get("transcript")]
    words = r.get("captions_first")
    if words:
        pat = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, words)) + r")(?!\w)", re.I)
        todo.sort(key=lambda i: not pat.search(i["title"]))   # stable: newest first within each
    return todo[:per_voice]


def add_captions(results: list[dict], cache: Path, per_voice: int = CAPTIONS_PER_VOICE,
                 per_run: int = CAPTIONS_PER_RUN, pause: float = CAPTIONS_PAUSE, also=()) -> dict:
    """Read the captions of each voice's newest long-form YouTube items (its own uploads
    and its guest spots). Shorts are skipped, and so are voices that already have podcast
    transcripts. Every voice gets its newest video before any voice gets a second one, so
    the per-run ceiling thins the read evenly. Captions are kept in `cache` by video id;
    `also` are folders to look in first (the store copy the producer fills).
    Stops asking YouTube for the whole run the first time it refuses this machine (cached
    captions are still used). Returns the counts for the manifest."""
    tally = {"read": 0, "cached": 0, "none": 0, "failed": 0, "skipped": 0, "stopped": None}
    asked = 0
    queues = [(r, captions_queue(r, per_voice)) for r in results if r.get("captions", True)]
    for turn in range(per_voice):
        for r, todo in queues:
            if turn >= len(todo):
                continue
            i = todo[turn]
            vid = VIDEO_RE.search(i["link"]).group(1)
            have = kept(f"{vid}.txt", [*also, cache])
            if have:
                text = have.read_text(encoding="utf-8")
                if text.strip():
                    i["transcript"] = text
                    tally["cached"] += 1
                else:
                    tally["none"] += 1
                continue
            if tally["stopped"] or asked >= per_run:
                tally["skipped"] += 1
                continue
            if asked:
                time.sleep(pause)
            asked += 1
            try:
                text = captions(vid)
            except ImportError:
                tally["stopped"] = ("youtube-transcript-api is not installed "
                                    "(uv pip install youtube-transcript-api)")
                continue
            except Exception as e:  # noqa: BLE001 - the title and description are still there
                name = type(e).__name__
                if name in ("IpBlocked", "RequestBlocked", "PoTokenRequired"):
                    tally["stopped"] = f"YouTube refused caption requests ({name}) at {r['name']}"
                else:
                    tally["failed"] += 1
                    r["errors"].append(f"captions of {i['title']!r}: {name}")
                continue
            cache.mkdir(parents=True, exist_ok=True)
            (cache / f"{vid}.txt").write_text(text or "", encoding="utf-8")   # empty = it has none
            if text:
                i["transcript"] = text
                tally["read"] += 1
            else:
                tally["none"] += 1
    return tally


AUDIO_PER_FEED = 5         # newest episodes per `audio` feed that get transcribed
WHISPER_MODEL = os.environ.get("CONSENSUS_WHISPER_MODEL", "mlx-community/whisper-large-v3-turbo")


FASTER_WHISPER_MODEL = os.environ.get("CONSENSUS_FASTER_WHISPER_MODEL", "turbo")
MEDIA_DIR = Path("social") / "consensus_media"   # inside the marketdata store
_faster = {}


def transcribe(path: Path) -> str:
    """Speech to text for one audio file, on this machine: mlx-whisper where it is
    installed (Apple silicon; needs ffmpeg), else faster-whisper (any CPU, the Windows
    producer; it bundles its own audio decoder). Raises ImportError when neither is."""
    try:
        import mlx_whisper
    except ImportError:
        from faster_whisper import WhisperModel
        if "model" not in _faster:
            _faster["model"] = WhisperModel(FASTER_WHISPER_MODEL, device="cpu", compute_type="int8")
        segments, _ = _faster["model"].transcribe(str(path), language="en")
        return " ".join(seg.text.strip() for seg in segments)
    return mlx_whisper.transcribe(str(path), path_or_hf_repo=WHISPER_MODEL)["text"]


def kept(name: str, folders) -> Path | None:
    """The first of `folders` that already holds the file `name`, else None."""
    return next((f / name for f in folders if (f / name).is_file()), None)


def audio_key(url: str) -> str:
    return hashlib.sha1(url.split("?")[0].encode()).hexdigest()[:16]


def audio_transcript(url: str, cache: Path, also=()) -> str:
    """The transcript of one podcast episode's audio. Kept in `cache` by the audio URL, so
    an episode is downloaded and transcribed once however many runs see it. `also` are
    folders to look in first and never write to (the store copy the producer fills)."""
    key = audio_key(url)
    done = kept(f"{key}.txt", [*also, cache])
    if done:
        return done.read_text(encoding="utf-8")
    done = cache / f"{key}.txt"
    cache.mkdir(parents=True, exist_ok=True)
    sound = cache / f"{key}.audio"
    try:
        sound.write_bytes(fetch(url, timeout=180))
        words = re.sub(r"\s+", " ", transcribe(sound)).strip()
    finally:
        sound.unlink(missing_ok=True)
    if len(words) > TRANSCRIPT_CAP:
        words = words[:TRANSCRIPT_CAP].rsplit(" ", 1)[0] + " …[cut]"
    text = textwrap.fill(words, 100)
    done.write_text(text, encoding="utf-8")
    return text


def add_audio(results: list[dict], cache: Path, also=(), per_run: int | None = None) -> dict:
    """Transcribe the episodes that `gather_voice` marked (`listen`), one at a time: the
    model uses the whole machine. `per_run` caps how many new ones a run takes on (the
    rest are counted as `waiting`). Stops for the run when the package or ffmpeg is
    missing."""
    tally = {"read": 0, "cached": 0, "failed": 0, "waiting": 0, "seconds": 0, "stopped": None}
    began = time.monotonic()
    for r in results:
        for i in r["items"]:
            if not i.pop("listen", False) or i.get("transcript") or tally["stopped"]:
                continue
            was_cached = bool(kept(f"{audio_key(i['audio'])}.txt", [*also, cache]))
            if not was_cached and per_run is not None and tally["read"] >= per_run:
                tally["waiting"] += 1
                continue
            try:
                i["transcript"] = audio_transcript(i["audio"], cache, also) or None
            except ImportError:
                tally["stopped"] = "mlx-whisper is not installed (pip install mlx-whisper; brew install ffmpeg)"
            except FileNotFoundError as e:   # ffmpeg missing
                tally["stopped"] = f"audio could not be decoded ({e}); is ffmpeg installed?"
            except Exception as e:  # noqa: BLE001 - the description is still there
                tally["failed"] += 1
                r["errors"].append(f"audio of {i['title']!r}: {type(e).__name__}: {e}")
            else:
                tally["cached" if was_cached else "read"] += 1
    tally["seconds"] = round(time.monotonic() - began)
    return tally


def in_window(items: list[dict], start: dt.datetime, end: dt.datetime) -> list[dict]:
    return [i for i in items if start <= i["date"] <= end]


CHANNEL_RE = re.compile(r'"(?:channelId|externalId)":"(UC[\w-]{22})"')


def youtube_feed_url(handle: str, cache: dict) -> str:
    """The upload feed for a channel id, or for a handle resolved through the channel
    page (cached in the gather folder so a rerun does not hit YouTube again)."""
    if re.fullmatch(r"UC[\w-]{22}", handle):
        cid = handle
    elif handle in cache:
        cid = cache[handle]
    else:
        page = fetch(f"https://www.youtube.com/@{handle}").decode("utf-8", "replace")
        m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', page) \
            or CHANNEL_RE.search(page)
        if not m:
            raise ValueError(f"no channel id on youtube.com/@{handle}")
        cid = cache[handle] = m.group(1)
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"


# --- guest appearances ------------------------------------------------------------------

def host_uploads(hosts: list[dict], start, end, yt_cache: dict) -> tuple[list[dict], list[str]]:
    """(items, errors): this window's uploads from the shows that interview the voices
    who mostly appear as guests (`[guests] hosts` in the source list, each a
    `{name, youtube}` pair). Each feed is fetched once, however many voices are matched
    against it; each item carries the `host` show's name."""
    def one(h):
        try:
            url = youtube_feed_url(h["youtube"], yt_cache)
            feed = parse_feed(fetch(url))
            got = in_window(feed, start, end)
            for i in got:
                i["feed"], i["host"] = url, h["name"]
            cut = len(feed) >= YT_FEED_CAP and len(got) == len(feed)
            return got, (f"guest host {h['name']}: feed is full and starts mid-week, "
                         "earlier uploads not checked") if cut else None
        except Exception as e:  # noqa: BLE001 - a dead host is a coverage note, not a crash
            return [], f"guest host {h.get('name', h)}: {type(e).__name__}: {e}"
    items, errors = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for got, err in pool.map(one, hosts):
            items += got
            if err:
                errors.append(err)
    return items, errors


def guest_spots(names: list[str], uploads: list[dict], have: set[str]) -> list[dict]:
    """The host uploads whose TITLE names the guest (whole words, any case), minus links
    the voice already has from its own feeds, YouTube Shorts and a show's repeat upload
    of the same title. A description is not matched: shows list past guests there. Each hit's title is prefixed with the show it was on."""
    pats = [re.compile(rf"(?<!\w){re.escape(n)}(?!\w)", re.I) for n in names if n.strip()]
    out, told = [], set()
    for i in uploads:
        if i["link"] in have or not any(p.search(i["title"]) for p in pats):
            continue
        # a Short is a clip of an interview already listed, and shows re-upload episodes
        same = (i["host"], re.sub(r"\W+", " ", i["title"]).strip().lower())
        if "/shorts/" in i["link"] or same in told:
            continue
        told.add(same)
        have.add(i["link"])
        out.append(dict(i, title=f"[guest on {i['host']}] {i['title']}"))
    return out


# --- one voice ------------------------------------------------------------------------

def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def episode(item: dict) -> tuple[str, str]:
    """What makes two feed items the same episode: link and title together. The link
    alone is not enough, because every CNBC podcast item links to the cnbc.com home page."""
    return item.get("link", ""), item.get("title", "")


def gather_voice(v: dict, start, end, paid_dir: Path, yt_cache: dict,
                 uploads: list[dict] | None = None) -> dict:
    """One voice's inputs for the window. `uploads` are the guest-host shows' items
    (`host_uploads`); a voice with a `guest` list gets the ones that name it."""
    out = {"name": v["name"], "group": v["group"], "callout": bool(v.get("callout")),
           "items": [], "local_files": [], "errors": [], "todo": [],
           "captions": v.get("captions", not v.get("podcasts")),
           "captions_first": v.get("captions_first", [])}
    urls = list(v.get("feeds", []))
    for h in v.get("youtube", []):
        try:
            urls.append(youtube_feed_url(h, yt_cache))
        except Exception as e:  # noqa: BLE001 - a dead handle is a coverage note, not a crash
            out["errors"].append(f"youtube @{h}: {e}")
    for url in urls:
        try:
            parsed = parse_feed(fetch(url))
            got = in_window(parsed, start, end)
            if "youtube.com/feeds" in url and len(parsed) >= YT_FEED_CAP \
                    and parsed[-1]["date"] > start:
                out["todo"].append(f"YouTube feed holds only the last {YT_FEED_CAP} uploads, "
                                   f"back to {parsed[-1]['date']:%b %d}: browse the channel's "
                                   "Videos tab for earlier ones")
            for i in got:
                i["feed"] = url
            out["items"] += got
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{url}: {type(e).__name__}: {e}")
    for url in v.get("podcasts", []):
        # a podcast feed is read like any feed, plus each episode's own transcript
        try:
            got = in_window(parse_feed(fetch(url)), start, end)
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{url}: {type(e).__name__}: {e}")
            continue
        seen = {episode(i) for i in out["items"]}
        got = [i for i in got if episode(i) not in seen]   # shows cross-post episodes
        for i in got:
            i["feed"] = url
            try:
                i["transcript"] = fetch_transcript(i)
            except Exception as e:  # noqa: BLE001 - the description is still there
                out["errors"].append(f"transcript of {i['title']!r}: {type(e).__name__}: {e}")
        out["items"] += got
    for url in v.get("audio", []):
        # a podcast with no transcript of its own: read like a feed, and the newest
        # episodes are marked to be transcribed from their audio (add_audio)
        try:
            got = in_window(parse_feed(fetch(url)), start, end)
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"{url}: {type(e).__name__}: {e}")
            continue
        seen = {episode(i) for i in out["items"]}
        got = [i for i in got if episode(i) not in seen]
        for n, i in enumerate(got):
            i["feed"] = url
            i["listen"] = n < v.get("audio_max", AUDIO_PER_FEED) and bool(i.get("audio"))
        out["items"] += got
    if v.get("guest") and uploads:
        out["items"] += guest_spots(v["guest"], uploads, {i["link"] for i in out["items"]})
    for key in v.get("local", []):
        if key == "retail_social":
            continue
        pattern = LOCAL_SOURCES.get(key)
        if not pattern:
            out["errors"].append(f"unknown local source {key!r}")
            continue
        lo = start - dt.timedelta(days=LOCAL_SLACK)
        for p in local_files(paid_dir, pattern):
            m = dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc)
            if lo <= m <= end:
                out["local_files"].append(str(p))
    out["todo"] += [f"open {u}" for u in v.get("browser", [])] + \
                   [f"mail: {q}" for q in v.get("mail", [])] + \
                   ([f"search: {v['search']}"] if v.get("search") else [])
    if v.get("note"):
        out["note"] = v["note"]
    if "retail_social" in v.get("local", []):
        out["todo"].append("fold in retail_social.json (pre-scored rows)")
    out["items"].sort(key=lambda i: i["date"], reverse=True)
    if out["items"] or out["local_files"]:
        out["status"] = "fetched"
    elif out["todo"]:
        out["status"] = "manual" if not out["errors"] else "manual, feed failed"
    elif out["errors"]:
        out["status"] = "failed"
    else:
        out["status"] = "nothing this week"
    return out


def voice_markdown(r: dict) -> str:
    lines = [f"# {r['name']}", "", f"Camp: {r['group']}" + ("  (also in the fades callout)" if r["callout"] else ""),
             f"Status: {r['status']}", ""]
    if r.get("note"):
        lines += [f"Note: {r['note']}", ""]
    for f in r["local_files"]:
        lines.append(f"- LOCAL FILE (read it): {f}")
    for t in r["todo"]:
        lines.append(f"- TODO: {t}")
    for e in r["errors"]:
        lines.append(f"- error: {e}")
    lines.append("")
    for i in r["items"]:
        lines += [f"## {i['date']:%a %b %d %H:%M} UTC · {i['title']}", i["link"], ""]
        if i.get("transcript_file"):
            lines += [f"TRANSCRIPT (read it): {i['transcript_file']}", ""]
        lines += [i["text"], ""]
    return "\n".join(lines)


def save_transcripts(r: dict, out: Path) -> int:
    """Write each episode transcript of a voice beside its file, as
    voices/<voice>/<date>-<title>.txt, and point the item at it. Returns how many."""
    n = 0
    for i in r["items"]:
        text = i.pop("transcript", None)
        if not text:
            continue
        folder = out / "voices" / slug(r["name"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{i['date']:%Y-%m-%d-%H%M}-{slug(i['title'])[:60]}.txt"
        path.write_text(f"{i['title']}\n{i['link']}\n\n{text}\n", encoding="utf-8")
        i["transcript_file"] = str(path)
        n += 1
    return n


def local_files(paid_dir: Path, patterns) -> list[Path]:
    """Files matching one pattern or several, relative to the paid folder. A leading "../"
    climbs out of it, for reports that are saved beside the folder, not in it."""
    found = []
    for pat in ([patterns] if isinstance(patterns, str) else patterns):
        base = paid_dir
        while pat.startswith("../"):
            base, pat = base.parent, pat[3:]
        if base.is_dir():
            found += base.glob(pat)
    return sorted(set(found))


#: What the numbers table reads from the marketdata store: (symbol, what it is, tier).
#: Futures are the UNADJUSTED front contract (a back-adjusted close is not a price anyone
#: saw); the table names the delivery month. Not in the store, so read elsewhere: single
#: stocks (NVDA), the cash S&P 500 and Nasdaq levels, the 10-year yield and the spot
#: dollar index (DX is the ICE future, which trades at a discount or premium to it).
PRICE_SYMBOLS = (
    ("SPY", "S&P 500 ETF", "raw"), ("QQQ", "Nasdaq 100 ETF", "raw"),
    ("ES", "S&P 500 future", "unadj"), ("NQ", "Nasdaq 100 future", "unadj"),
    ("VIX", "VIX index", "raw"), ("MOVE", "MOVE bond volatility index", "raw"),
    ("ZN", "10-year Treasury note future (price, not yield)", "unadj"),
    ("TLT", "Long Treasury ETF", "raw"), ("HYG", "High-yield credit ETF", "raw"),
    ("DX", "US dollar index future (not the spot index)", "unadj"),
    ("CL", "WTI crude future", "unadj"), ("GC", "Gold future", "unadj"),
    ("BTC", "CME bitcoin future (not spot)", "unadj"), ("IBIT", "Bitcoin ETF", "raw"),
    ("ZC", "Corn future (cents a bushel; Ags section)", "unadj"),
    ("ZS", "Soybean future (cents a bushel; Ags section)", "unadj"),
    ("ZW", "Chicago wheat future (cents a bushel; Ags section)", "unadj"),
)


def prices(store: Path, week: dt.date) -> str:
    """Closes for the numbers table, from the marketdata store: the last close on or
    before the week's Sunday, the close a week earlier, and the week's range. Read from
    disk so the table is not a day behind (Matt, Dec 20: web search found Thursday's
    prices for a week that ended on Friday)."""
    head = [f"# Closes for the week ending {week} (from the marketdata store)", ""]
    os.environ.setdefault("MARKETDATA_STORE", str(store))
    try:
        import marketdata as md
        if getattr(md, "__file__", None) is None:   # a bare namespace package, not the library
            raise ImportError("marketdata is not installed in this environment")
    except Exception as e:  # noqa: BLE001 - no store is a note for the scorer, not a crash
        return "\n".join(head + [f"marketdata is not importable ({e}): read every close "
                                  "from the TradingView connector instead.", ""])
    start = (week - dt.timedelta(days=21)).isoformat()
    rows, missing = [], []
    for sym, what, tier in PRICE_SYMBOLS:
        try:
            df = md.get_bars(sym, tier, start=start, end=week.isoformat())
            df = df[df["Close"].notna()]
            wk = df[df.index.date > week - dt.timedelta(days=7)]
            before = df[df.index.date <= week - dt.timedelta(days=7)]
            if wk.empty:
                missing.append(f"{sym}: no bar inside the week (newest {df.index[-1].date() if len(df) else 'none'})")
                continue
            last, day = wk.iloc[-1], wk.index[-1].date()
            prev_day = df["Close"].iloc[-2] if len(df) > 1 else None
            prev_wk = before["Close"].iloc[-1] if len(before) else None
            pct = lambda a, b: f"{100 * (a / b - 1):+.1f}%" if b else "-"   # noqa: E731
            month = last.get("Delivery Month")
            rolled = (month == month and len(before)
                      and before.iloc[-1].get("Delivery Month") != month)
            lo, hi = wk["Close"].idxmin(), wk["Close"].idxmax()
            rows.append(f"| {sym} | {what}{f' ({int(month)})' if month == month and month else ''} | "
                        f"{day:%a %b %d} | {last['Close']:,.2f} | {pct(last['Close'], prev_day)} | "
                        f"{'rolled' if rolled else pct(last['Close'], prev_wk)} | {wk['Close'].min():,.2f} ({lo:%b %d}) | "
                        f"{wk['Close'].max():,.2f} ({hi:%b %d}) |")
        except Exception as e:  # noqa: BLE001
            missing.append(f"{sym}: {type(e).__name__}: {str(e)[:120]}")
    out = head + ["| Symbol | What | Last close | Close | Day | Week | Low close | High close |",
                  "|---|---|---|---|---|---|---|---|", *rows, ""]
    if missing:
        out += ["Not read:", *[f"- {m}" for m in missing], ""]
    out += ["Week = change from the last close of the week before. 'rolled' means the front "
            "future changed delivery month since then, so the two closes are different "
            "contracts: take the week's change from the ETF row or the cash index.",
            "A last close earlier than Friday means the store has not caught up (the Windows "
            "producer delivers futures after 20:55 ET and equities after 17:30 ET): say so, "
            "do not print it as the week's close.",
            "Not in the store (read from the TradingView connector, daily bars, and date each "
            "one): NVDA and any other single stock, the cash S&P 500 and Nasdaq Composite, the "
            "10-year yield and 2s10s, the spot dollar index (TVC:DXY), spot bitcoin.", ""]
    return "\n".join(out)


# --- grains: fund positioning for the Ags section ---------------------------------------

AG_CROPS = (("ZC", "Corn"), ("ZS", "Soybeans"), ("ZW", "Wheat"))   # ZW: Chicago SRW
AG_RANGE_WEEKS = 156
#: The CFTC's first Monday snapshot. From here a Monday-dated report is the mid-week extra
#: (out on Wednesday) and the Wednesday-dated one (out on Friday) continues the weekly
#: series; before it, a Monday date was a holiday week's only report.
SEMIWEEKLY_FROM = dt.date(2026, 12, 14)


def cot_reports(dates, day: dt.date) -> tuple[list[dt.date], dt.date]:
    """(the report dates to read, oldest first, and the one the newest is compared with),
    from every report date on file, for a page built on `day`.

    The weekly series, unless a Monday snapshot is newer than every weekly report out by
    then: a holiday held the Wednesday report back (Christmas week 2026 stopped at Dec 16
    with Dec 21 already in the store). That snapshot then goes on the end, compared with
    the Monday before it so the change still spans one week, or with the last weekly report
    at least five days older when there is none.

    A report counts from two days after its date, when it is published, so a rebuilt week
    never shows numbers its readers could not have had."""
    out = sorted({d for d in dates if d <= day - dt.timedelta(days=2)})
    extra = [d for d in out if d >= SEMIWEEKLY_FROM and d.weekday() == 0]
    weekly = [d for d in out if d not in extra]
    if extra and weekly and extra[-1] > weekly[-1]:
        now = extra[-1]
        before = [d for d in extra if d == now - dt.timedelta(days=7)] \
            or [d for d in weekly if (now - d).days >= 5]
        if before:
            return weekly + [now], before[-1]
    if len(weekly) < 2:
        raise ValueError("no weekly reports")
    return weekly, weekly[-2]


def ag_funds(store: Path, day: dt.date) -> dict:
    """Managed money's net position per crop as of the newest CFTC report released by `day`
    (`cot_reports` picks it), in the shape the week's `ags` section takes. Futures and
    options combined, the basis the grain press quotes."""
    os.environ.setdefault("COTDATA_STORE", str(store))
    from cotdata import get_cot
    out, dates = {"crops": []}, set()
    for sym, crop in AG_CROPS:
        df = get_cot(sym, report="disagg", combined=True, cadence="all")
        series = (df["M_Money_Positions_Long_All"].astype(float)
                  - df["M_Money_Positions_Short_All"].astype(float)).dropna()
        net = {t.date(): int(v) for t, v in series.items()}
        try:
            reports, before = cot_reports(net, day)
        except ValueError as e:
            raise ValueError(f"{sym}: {e} in {store}") from None
        now, span = reports[-1], [net[d] for d in reports[-AG_RANGE_WEEKS:]]
        dates.add((now.isoformat(), before.isoformat()))
        out["crops"].append({"crop": crop, "funds": {
            "net": net[now], "change": net[now] - net[before],
            "low": min(span), "high": max(span)}})
    if len(dates) != 1:
        raise ValueError(f"the crops are on different reports: {sorted(dates)}")
    out["funds_date"], out["funds_prev"] = dates.pop()
    return out


def ag_podcasts(config: dict, start, end, out: Path) -> dict[str, str]:
    """Read the `[[ags]]` sources that have a podcast feed the way a voice is read, with
    their transcripts, into voices/. They stay out of the manifest and INDEX, which list
    the scored voices. Returns {name: one line on what was found}."""
    got = {}
    for s in config.get("ags", []):
        if not s.get("podcasts"):
            continue
        r = gather_voice({**s, "group": "Ags (never scored)"}, start, end, out, {})
        n = save_transcripts(r, out)
        path = out / "voices" / f"{slug(s['name'])}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(voice_markdown(r), encoding="utf-8")
        got[s["name"]] = (f"{len(r['items'])} episodes, {n} with transcripts: "
                          f"voices/{path.name}" + "".join(f"; error: {e}" for e in r["errors"]))
    return got


def ags(store: Path, day: dt.date, config: dict, read: dict[str, str] | None = None) -> str:
    """ags.md: the fund numbers ready to paste, then where to read the other two columns.
    `read` is what `ag_podcasts` found."""
    head = [f"# Ags section, inputs up to {day} (beside the score, never a stance row)", ""]
    try:
        funds = ["Fund positioning, computed from the cotdata store. Copy as is:", "```json",
                 json.dumps(ag_funds(store, day), indent=1), "```", ""]
    except Exception as e:  # noqa: BLE001 - no store is a note for the scorer, not a crash
        funds = [f"Fund positioning NOT READ ({type(e).__name__}: {str(e)[:200]}). Keep last "
                 "week's numbers with their dates, or leave the section out.", ""]
    todo = ["Still to read:"]
    for s in config.get("ags", []):
        todo.append(f"- {s['name']}: {s['note']}")
        if s["name"] in (read or {}):
            todo.append(f"  - {read[s['name']]}")
        todo += [f"  - {u}" for u in s.get("browser", [])]
    return "\n".join(head + funds + todo + ["", "Closes: the ZC, ZS and ZW rows of prices.md.", ""])


# --- the year-ahead page: dollar index positioning --------------------------------------

CFTC_LEGACY = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"   # futures only
DOLLAR_INDEX = "098662"


def dollar_cot(rows: list[dict], day: dt.date) -> dict:
    """Speculators' (non-commercial) net position in dollar index futures as of the newest
    report out by `day` (`cot_reports` picks it, as for the grains), with its three-year
    range. `pct` is the share of the other reports in that range with a lower net. `rows`
    are the CFTC's own, in any order."""
    net = {dt.date.fromisoformat(r["report_date_as_yyyy_mm_dd"][:10]):
           int(r["noncomm_positions_long_all"]) - int(r["noncomm_positions_short_all"])
           for r in rows}
    dates = cot_reports(net, day)[0][-AG_RANGE_WEEKS:]
    span = [net[d] for d in dates]
    now = span[-1]
    return {"date": dates[-1].isoformat(), "net": now, "low": min(span), "high": max(span),
            "pct": round(100 * sum(v < now for v in span[:-1]) / (len(span) - 1))}


def outlook_inputs(day: dt.date) -> str:
    """outlook.md: the `cot` block for the crowded long-dollar row, ready to paste."""
    head = f"# Year-ahead page, inputs up to {day}\n\n"
    query = urllib.parse.urlencode({
        "$select": "report_date_as_yyyy_mm_dd,noncomm_positions_long_all,noncomm_positions_short_all",
        "$where": f"cftc_contract_market_code='{DOLLAR_INDEX}'",
        "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": "250"})
    try:
        cot = dollar_cot(json.loads(fetch(f"{CFTC_LEGACY}?{query}")), day)
    except Exception as e:  # noqa: BLE001 - no report is a note for the scorer, not a crash
        return head + (f"Dollar index positioning NOT READ ({type(e).__name__}: {str(e)[:200]}). "
                       "Keep last week's `cot` block with its date.\n")
    return head + ("`cot` for the \"long-dollar trade gets crowded\" row, from the CFTC. Copy as "
                   f"is:\n```json\n{json.dumps(cot, indent=1)}\n```\n")


# --- surveys, retail, last week ---------------------------------------------------------

def surveys(store: Path) -> str:
    """AAII bull/neutral/bear and NAAIM exposure, last six readings each, official and
    provisional side by side. Licensed data: stays in the gather folder, never committed."""
    try:
        import pandas as pd
    except ImportError:
        return "pandas is not installed: read AAII from aaii.com/sentimentsurvey and NAAIM from naaim.org\n"
    base = store / "bars" / "series"
    out = ["# Surveys (from the marketdata store; licensed, do not commit raw values beyond the headline)", ""]
    for folder, names in (("aaii", ["AAII_BULLISH", "AAII_NEUTRAL", "AAII_BEARISH"]),
                          ("naaim", ["NAAIM_EXPOSURE"])):
        for name in names:
            for suffix in ("", "_PROVISIONAL"):
                p = base / folder / f"{name}{suffix}.parquet"
                if not p.is_file():
                    continue
                try:
                    df = pd.read_parquet(p).tail(6)
                except Exception as e:  # noqa: BLE001
                    out.append(f"{p.name}: unreadable ({e})")
                    continue
                out += [f"## {name}{suffix}", "```", df.to_string(), "```", ""]
    return "\n".join(out) + "\n" + meisler_poll(store)


#: Helene Meisler's Saturday poll: the store's live file, else the repo's seed (the same
#: choice components/meisler_card.py makes).
MEISLER_STORE_FILE = Path("social") / "meisler_poll" / "polls.csv"
MEISLER_SEED = REPO / "src" / "components" / "meisler_poll.csv"


def meisler_poll(store: Path, weeks: int = 6) -> str:
    """The newest `weeks` Saturday polls (public, typed in by hand on the Windows box)."""
    import pandas as pd
    path = store / MEISLER_STORE_FILE
    path = path if path.is_file() else MEISLER_SEED
    try:
        df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    except Exception as e:  # noqa: BLE001
        return f"\n# Helene Meisler's Saturday poll\n{path}: unreadable ({e})\n"
    if df.empty:
        return ""
    df["net"] = df["up"] - df["down"]
    newest, net = df.index[-1], df["net"]
    rank = int((net > net.iloc[-1]).sum()) + 1  # as the card counts it: ties share the better rank
    stale = "" if newest.date() >= week_saturday() else (
        f"  STALE: no poll typed in for {week_saturday()} yet "
        "(Matt adds it with meisler-week.cmd on the Windows box)")
    return "\n".join([
        "", "# Helene Meisler's Saturday poll (next 100 S&P points: Up or Down; x.com/Chartfest1)",
        f"Newest {newest:%Y-%m-%d}: net {net.iloc[-1]:+.1f}, #{rank} most bullish of {len(df)} "
        f"polls since {df.index[0]:%b %Y}. Past +/-30 is rare (her own threshold).{stale}",
        "```", df[["up", "down", "net", "votes"]].tail(weeks).to_string(), "```", ""])


def week_saturday(today: dt.date | None = None) -> dt.date:
    """The latest Saturday on or before `today`."""
    today = today or dt.date.today()
    return today - dt.timedelta(days=(today.weekday() - 5) % 7)


RETAIL_DIR = Path("social") / "retail_social"  # inside the marketdata store


def retail_summary(vps: str | None, week: dt.date, store: Path | None = None,
                   live: bool = False) -> tuple[dict | None, str]:
    """The retail social summary for the week ending `week`: the marketdata store's copy
    first (written on the Windows producer and synced to the Mac), then the VPS. `live`
    is the midweek check's read of the days up to `week`: the store holds a summary only
    for finished weeks, so it is worked out here from the store's synced copy of the raw
    tables (ape.csv, stocktwits.csv); the old VPS collector is asked only when that copy
    is missing (read-only: it prints to stdout)."""
    if store is not None and live:
        # the week so far, worked out here from the store's synced copy of the raw tables
        folder = store / RETAIL_DIR
        try:
            sys.path.insert(0, str(REPO / "src"))
            import retail_social as rs
            con = rs.from_export(folder)
        except Exception as e:  # noqa: BLE001 - a bad copy falls through to the VPS
            con, why = None, f"{folder} unreadable ({e})"
        else:
            why = f"no ape.csv and stocktwits.csv in {folder}"
        if con is not None:
            got = rs.newest(con)
            late = [f"{k} {v or 'none'}" for k, v in (("Reddit", got["ape"]),
                                                      ("StockTwits", got["st"]))
                    if not v or v < (week - dt.timedelta(days=1)).isoformat()]
            note = (f"; STALE, newest {', '.join(late)}: the store's nightly export has not "
                    "caught up, say so in the check" if late else
                    f"; newest Reddit day {got['ape']}, StockTwits {got['st']}")
            return rs.summarize(con, week), f"ok (summarized from {folder}{note})"
        if not vps:
            return None, f"{why} and CONSENSUS_VPS not set: retail summary skipped"
    if store is not None and not live:
        local = store / RETAIL_DIR / "weekly" / f"{week.isoformat()}.json"
        if local.is_file():
            try:
                return json.loads(local.read_text(encoding="utf-8")), f"ok ({local})"
            except json.JSONDecodeError as e:
                return None, f"{local} is not JSON: {e}"
        if not vps:
            return None, f"no {local} and CONSENSUS_VPS not set: retail summary skipped"
    if not vps:
        return None, "CONSENSUS_VPS not set: retail summary skipped"
    remote = (f"/usr/bin/python3 /root/trading_workspace/cot-analyzer/scripts/retail_social.py "
              f"summarize --week {week.isoformat()}" if live
              else f"cat /root/retail_social/{week.isoformat()}.json")
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", vps,
                            remote],
                           capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return None, f"ssh failed: {e}"
    if r.returncode:
        return None, f"ssh {vps}: {r.stderr.strip() or 'exit ' + str(r.returncode)}"
    try:
        return json.loads(r.stdout), f"ok (ssh {vps})"
    except json.JSONDecodeError as e:
        return None, f"summary is not JSON: {e}"


def previous_week(week: dt.date) -> Path | None:
    older = sorted(p for p in WEEKS_DIR.glob("*.json")
                   if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem) and p.stem < week.isoformat())
    return older[-1] if older else None


# --- main ----------------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--week", help="week-end Sunday, YYYY-MM-DD (default: the Sunday on or before today)")
    ap.add_argument("--out", help="output folder (default: $CONSENSUS_GATHER_OUT/<week>)")
    ap.add_argument("--vps", default=os.environ.get("CONSENSUS_VPS"))
    ap.add_argument("--paid-dir", default=os.environ.get("CONSENSUS_PAID_DIR", "~/Downloads/trading-stuff"))
    ap.add_argument("--store", default=os.environ.get("MARKETDATA_STORE", "~/code/marketdata_store"))
    ap.add_argument("--cot-store", default=os.environ.get("COTDATA_STORE", "~/code/cotdata_store"))
    ap.add_argument("--only", help="comma-separated voice names (for a quick test)")
    ap.add_argument("--no-audio", action="store_true",
                    help="skip transcribing podcast audio (descriptions only)")
    ap.add_argument("--no-captions", action="store_true",
                    help="skip reading YouTube captions (titles and descriptions only)")
    ap.add_argument("--midweek", nargs="?", const="today", metavar="DATE",
                    help="gather for a midweek check instead: the days since the last "
                         "Sunday up to DATE (default today), into <out root>/midweek-DATE")
    args = ap.parse_args(argv)

    root = Path(os.environ.get("CONSENSUS_GATHER_OUT", "~/.cache/consensus-weekly")).expanduser()
    midweek = None
    if args.midweek:
        midweek = dt.date.today() if args.midweek == "today" else dt.date.fromisoformat(args.midweek)
        week, start, end = midweek_window(midweek)   # `week` is the Sunday it follows
        if midweek == week:
            print("consensus_gather: today is Sunday; a midweek check runs Monday to "
                  "Saturday", file=sys.stderr)
            return 1
        out = Path(args.out or root / f"midweek-{midweek.isoformat()}").expanduser()
    else:
        week = dt.date.fromisoformat(args.week) if args.week else week_of(dt.date.today())
        if week.weekday() != 6:
            print(f"note: {week} is not a Sunday; using it anyway", file=sys.stderr)
        start, end = window(week)
        out = Path(args.out or root / week.isoformat()).expanduser()
    (out / "voices").mkdir(parents=True, exist_ok=True)

    config = tomllib.loads(SOURCES.read_text(encoding="utf-8"))
    voices = config["voice"]
    if args.only:
        keep = {n.strip() for n in args.only.split(",")}
        voices = [v for v in voices if v["name"] in keep]
    cache_path = out / "youtube_ids.json"
    yt_cache = json.loads(cache_path.read_text()) if cache_path.is_file() else {}
    paid_dir = Path(args.paid_dir).expanduser()

    hosts = config.get("guests", {}).get("hosts", [])
    uploads, host_errors = host_uploads(hosts, start, end, yt_cache) \
        if any(v.get("guest") for v in voices) else ([], [])
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(
            lambda v: gather_voice(v, start, end, paid_dir, yt_cache, uploads), voices))
    cache_path.write_text(json.dumps(yt_cache, indent=1))

    media = Path(args.store).expanduser() / MEDIA_DIR   # filled by scripts/consensus_media.py
    caps = ({"read": 0, "cached": 0, "none": 0, "failed": 0, "skipped": 0,
             "stopped": "--no-captions"} if args.no_captions
            else add_captions(results, root / "captions", also=[media / "captions"]))
    heard = ({"read": 0, "cached": 0, "failed": 0, "waiting": 0, "seconds": 0,
              "stopped": "--no-audio"}
             if args.no_audio else add_audio(results, root / "audio", also=[media / "audio"]))
    transcripts = 0
    for r in results:
        for i in r["items"]:
            i.pop("listen", None)
        transcripts += save_transcripts(r, out)
        r["file"] = f"voices/{slug(r['name'])}.md"
        (out / r["file"]).write_text(voice_markdown(r), encoding="utf-8")

    (out / "surveys.md").write_text(surveys(Path(args.store).expanduser()), encoding="utf-8")
    (out / "prices.md").write_text(prices(Path(args.store).expanduser(), midweek or week), encoding="utf-8")
    if not midweek:
        (out / "ags.md").write_text(
            ags(Path(args.cot_store).expanduser(), dt.date.today() if week > dt.date.today()
                else week, config, ag_podcasts(config, start, end, out)), encoding="utf-8")
        (out / "outlook.md").write_text(outlook_inputs(min(week, dt.date.today())),
                                        encoding="utf-8")
    store = Path(args.store).expanduser()
    retail, retail_status = retail_summary(args.vps, midweek or week, store, live=bool(midweek))
    if retail is not None:
        (out / "retail_social.json").write_text(json.dumps(retail, indent=1), encoding="utf-8")
    if midweek:
        # the Sunday this check follows is the file to compare against
        prev = REPO / "consensus" / f"{week.isoformat()}.json"
        prev = prev if prev.is_file() else None
    else:
        prev = previous_week(week)
    captures = [] if midweek else midweek_captures(root, week)

    manifest = {
        "week": week.isoformat(), "window": [start.isoformat(), end.isoformat()],
        "midweek": midweek.isoformat() if midweek else None,
        "midweek_captures": [str(c) for c in captures],
        "podcast_transcripts": (transcripts - caps["read"] - caps["cached"]
                                - heard["read"] - heard["cached"]),
        "audio_transcripts": heard,
        "youtube_captions": caps,
        "guest_hosts": {"watched": len(hosts), "uploads": len(uploads), "errors": host_errors},
        "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "previous_week": str(prev) if prev else None,
        "retail_social": retail_status,
        "voices": [{k: r[k] for k in ("name", "group", "callout", "status", "file", "local_files", "todo", "errors")}
                   | {"items": len(r["items"])} for r in results],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")

    if midweek:
        idx = [f"# Midweek check inputs for {midweek} ({start:%b %d}–{end:%b %d})", "",
               f"Sunday's snapshot to compare against: {prev or 'NOT FOUND: stop and report'}",
               f"Retail social, the week so far: {retail_status}", ""]
    else:
        idx = [f"# Consensus inputs for week ending {week} ({start:%b %d}–{end:%b %d})", "",
               f"Previous week: {prev or 'none'}", f"Retail social summary: {retail_status}",
               "Surveys: surveys.md",
               "Closes for the numbers table: prices.md",
               "Ags section (funds computed, USDA and the grain analysts to read): ags.md",
               "Dollar index positioning for the year-ahead page: outlook.md", ""]
        for c in captures:
            idx.insert(-1, f"Midweek capture (headlines the short feeds have since dropped): {c}/INDEX.md")
    idx.insert(-1, f"YouTube captions: {caps['read']} videos read, {caps['cached']} already "
                   f"done, {caps['none']} had none, {caps['failed']} failed, {caps['skipped']} "
                   "left unread (ceiling or refusal)" + (f"; STOPPED: {caps['stopped']}" if caps["stopped"] else ""))
    idx.insert(-1, f"Podcast audio: {heard['read']} episodes transcribed in {heard['seconds']} s, "
                   f"{heard['cached']} already done, {heard['failed']} failed"
                   + (f"; STOPPED: {heard['stopped']}" if heard["stopped"] else ""))
    if hosts:
        idx.insert(-1, f"Guest spots: {len(uploads)} uploads from {len(hosts)} host shows "
                       f"matched against guest names ({len(host_errors)} hosts failed or cut short)")
        idx[-1:-1] = [f"- {e}" for e in host_errors]
    for g in dict.fromkeys(r["group"] for r in results):
        idx.append(f"## {g}")
        for r in (r for r in results if r["group"] == g):
            bits = [f"{len(r['items'])} items"] if r["items"] else []
            bits += [f"{len(r['local_files'])} local files"] if r["local_files"] else []
            bits += [f"{len(r['todo'])} to-dos"] if r["todo"] else []
            bits += [f"{len(r['errors'])} errors"] if r["errors"] else []
            idx.append(f"- [ ] {r['name']}{' (callout)' if r['callout'] else ''}: {r['status']}; "
                       f"{', '.join(bits) or 'nothing'} → {r['file']}")
        idx.append("")
    (out / "INDEX.md").write_text("\n".join(idx), encoding="utf-8")

    n_ok = sum(r["status"] == "fetched" for r in results)
    print(f"consensus_gather: {'midweek ' + str(midweek) + ', since' if midweek else 'week'} {week}, "
          f"{n_ok}/{len(results)} voices fetched, "
          f"retail: {retail_status}\n{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
