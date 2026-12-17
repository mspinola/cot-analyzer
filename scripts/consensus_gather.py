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

plus the AAII and NAAIM readings from the marketdata store and the previous week's
snapshot. Voices with `browser` or `search` entries are listed as to-dos for the job.

Output, in OUT (default ~/.cache/consensus-weekly/<week>/, outside the public repo):

    manifest.json      every voice: status, item count, files, to-dos
    INDEX.md           the same as a checklist the job works down
    voices/<slug>.md   one file per voice with its items
    surveys.md         AAII and NAAIM, last six readings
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
import html
import json
import os
import re
import subprocess
import sys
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
    "42macro_ath": "42Macro/transcripts/ath/*.pdf",   # weekly Around the Horn transcript
    "42macro_msr": "42Macro/transcripts/msr/*",       # Macro Scouting Report
    "howell": "Howell/*.pdf",                         # CrossBorder Global Liquidity Watch
}
LOCAL_SLACK = 3
#: YouTube's channel feed returns only the newest 15 uploads; a busy channel's week can
#: start before the oldest of them, which the gatherer flags as a to-do.
YT_FEED_CAP = 15

ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"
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
    items = [i for i in items if i["date"] is not None]
    return sorted(items, key=lambda i: i["date"], reverse=True)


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


# --- one voice ------------------------------------------------------------------------

def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def gather_voice(v: dict, start, end, paid_dir: Path, yt_cache: dict) -> dict:
    out = {"name": v["name"], "group": v["group"], "callout": bool(v.get("callout")),
           "items": [], "local_files": [], "errors": [], "todo": []}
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
    for key in v.get("local", []):
        if key == "retail_social":
            continue
        pattern = LOCAL_SOURCES.get(key)
        if not pattern:
            out["errors"].append(f"unknown local source {key!r}")
            continue
        lo = start - dt.timedelta(days=LOCAL_SLACK)
        for p in sorted(paid_dir.glob(pattern)):
            m = dt.datetime.fromtimestamp(p.stat().st_mtime, dt.timezone.utc)
            if lo <= m <= end:
                out["local_files"].append(str(p))
    out["todo"] += [f"open {u}" for u in v.get("browser", [])] + \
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
        lines += [f"## {i['date']:%a %b %d %H:%M} UTC · {i['title']}", i["link"], "", i["text"], ""]
    return "\n".join(lines)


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
    return "\n".join(out) + "\n"


RETAIL_DIR = Path("social") / "retail_social"  # inside the marketdata store


def retail_summary(vps: str | None, week: dt.date,
                   store: Path | None = None) -> tuple[dict | None, str]:
    """The week's retail summary: the marketdata store's copy first, then the VPS."""
    if store is not None:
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
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", vps,
                            f"cat /root/retail_social/{week.isoformat()}.json"],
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
    ap.add_argument("--only", help="comma-separated voice names (for a quick test)")
    args = ap.parse_args(argv)

    week = dt.date.fromisoformat(args.week) if args.week else week_of(dt.date.today())
    if week.weekday() != 6:
        print(f"note: {week} is not a Sunday; using it anyway", file=sys.stderr)
    start, end = window(week)
    out = Path(args.out or Path(os.environ.get("CONSENSUS_GATHER_OUT", "~/.cache/consensus-weekly")).expanduser()
               / week.isoformat()).expanduser()
    (out / "voices").mkdir(parents=True, exist_ok=True)

    voices = tomllib.loads(SOURCES.read_text(encoding="utf-8"))["voice"]
    if args.only:
        keep = {n.strip() for n in args.only.split(",")}
        voices = [v for v in voices if v["name"] in keep]
    cache_path = out / "youtube_ids.json"
    yt_cache = json.loads(cache_path.read_text()) if cache_path.is_file() else {}
    paid_dir = Path(args.paid_dir).expanduser()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda v: gather_voice(v, start, end, paid_dir, yt_cache), voices))
    cache_path.write_text(json.dumps(yt_cache, indent=1))

    for r in results:
        r["file"] = f"voices/{slug(r['name'])}.md"
        (out / r["file"]).write_text(voice_markdown(r), encoding="utf-8")

    (out / "surveys.md").write_text(surveys(Path(args.store).expanduser()), encoding="utf-8")
    retail, retail_status = retail_summary(args.vps, week, Path(args.store).expanduser())
    if retail is not None:
        (out / "retail_social.json").write_text(json.dumps(retail, indent=1), encoding="utf-8")
    prev = previous_week(week)

    manifest = {
        "week": week.isoformat(), "window": [start.isoformat(), end.isoformat()],
        "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "previous_week": str(prev) if prev else None,
        "retail_social": retail_status,
        "voices": [{k: r[k] for k in ("name", "group", "callout", "status", "file", "local_files", "todo", "errors")}
                   | {"items": len(r["items"])} for r in results],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")

    idx = [f"# Consensus inputs for week ending {week} ({start:%b %d}–{end:%b %d})", "",
           f"Previous week: {prev or 'none'}", f"Retail social summary: {retail_status}",
           "Surveys: surveys.md", ""]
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
    print(f"consensus_gather: week {week}, {n_ok}/{len(results)} voices fetched, "
          f"retail: {retail_status}\n{out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
