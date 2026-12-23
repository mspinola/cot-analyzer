#!/usr/bin/env python3
"""Daily media collector for the consensus snapshot: text for the voices that only talk.

Runs on the always-on Windows producer (docs/consensus-publishing.md, "The daily media
collector"), so the Sunday and Wednesday jobs on the Mac find the text already in the
marketdata store and do not have to make it:

- podcast audio -> text, for the voices with `audio` feeds in config/consensus_sources.toml
  (the CNBC shows, Barron's, WSJ, FT, Schwab, Motley Fool, Reuters, Eisman). A few new episodes
  a run, oldest first, each once.
- YouTube captions, for the voices with `youtube` channels and for guest interviews. A few
  videos a run, slowly: YouTube blocks an address that asks for many at once, and asking a
  little every day also catches the videos a busy channel's 15-item feed would have
  dropped by Sunday.

    python scripts/consensus_media.py collect            # one daily pass
    python scripts/consensus_media.py collect --no-captions --max-audio 2
    python scripts/consensus_media.py status             # what the store holds

Everything is written under $MARKETDATA_STORE/social/consensus_media/:

    audio/<key>.txt        one episode's transcript (key = hash of the audio URL)
    captions/<video>.txt   one video's captions (empty file = the video has none)
    index.tsv              one line per file: when, kind, key, voice, date, title, link
    _state/                the collector's own notes (YouTube channel ids)

The Mac's gatherer looks there first (scripts/consensus_gather.py) and only makes for
itself what is missing. Nothing here is published: the transcripts are for the scorer.

Needs: faster-whisper (or mlx-whisper on a Mac) for audio, youtube-transcript-api for
captions. Either can be missing; that half is then skipped with a line in the log.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consensus_gather as g  # noqa: E402

DAYS_BACK = 8            # how far back a pass looks for episodes and videos it has not done
MAX_AUDIO = 6            # new episodes transcribed in one pass
MAX_CAPTIONS = 20        # caption requests to YouTube in one pass
MEDIA_KEYS = ("youtube", "audio", "audio_max", "guest", "captions", "captions_first")


def media_voices(config: dict) -> list[dict]:
    """The voices this collector has work for, cut down to the keys it reads, so a pass
    does not fetch news feeds or podcast transcripts that the Mac reads for itself."""
    out = []
    for v in config["voice"]:
        if v.get("podcasts") and not v.get("audio"):
            continue    # these come with their own transcripts
        if v.get("youtube") or v.get("audio") or v.get("guest"):
            out.append({"name": v["name"], "group": v["group"],
                        **{k: v[k] for k in MEDIA_KEYS if k in v}})
    return out


def log_new(media: Path, kind: str, results: list[dict], before: set[str]) -> int:
    """Append one index line for each file this pass added to `media/<kind>`."""
    folder = media / kind
    new = {p.stem for p in folder.glob("*.txt")} - before if folder.is_dir() else set()
    if not new:
        return 0
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    lines = []
    for r in results:
        for i in r["items"]:
            key = (g.audio_key(i["audio"]) if kind == "audio" and i.get("audio")
                   else (g.VIDEO_RE.search(i["link"]) or [None, None])[1] if kind == "captions"
                   else None)
            if key in new:
                new.discard(key)
                title = " ".join(i["title"].split())
                lines.append("\t".join([now, kind, key, r["name"], f"{i['date']:%Y-%m-%d}",
                                        title, i["link"]]))
    with (media / "index.tsv").open("a", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in lines))
    return len(lines)


def collect(args) -> int:
    store = Path(args.store).expanduser()
    media = store / g.MEDIA_DIR
    state = media / "_state"
    state.mkdir(parents=True, exist_ok=True)
    config = g.tomllib.loads(g.SOURCES.read_text(encoding="utf-8"))
    voices = media_voices(config)
    if args.only:
        keep = {n.strip() for n in args.only.split(",")}
        voices = [v for v in voices if v["name"] in keep]

    end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    start = end - dt.timedelta(days=args.days + 1)
    ids_path = state / "youtube_ids.json"
    yt_cache = json.loads(ids_path.read_text()) if ids_path.is_file() else {}
    hosts = config.get("guests", {}).get("hosts", [])
    want_captions = not args.no_captions
    uploads, host_errors = (g.host_uploads(hosts, start, end, yt_cache)
                            if want_captions and any(v.get("guest") for v in voices) else ([], []))
    if not want_captions:
        voices = [{k: x for k, x in v.items() if k not in ("youtube", "guest")} for v in voices]
    results = [g.gather_voice(v, start, end, store / "_none", yt_cache, uploads) for v in voices]
    ids_path.write_text(json.dumps(yt_cache, indent=1))

    def stems(kind):
        return {p.stem for p in (media / kind).glob("*.txt")} if (media / kind).is_dir() else set()
    had_audio, had_caps = stems("audio"), stems("captions")

    caps = {"read": 0, "stopped": "--no-captions"}
    if want_captions:
        caps = g.add_captions(results, media / "captions", per_run=args.max_captions,
                              pause=args.pause)
    heard = {"read": 0, "stopped": "--no-audio"}
    if not args.no_audio:
        # oldest first, so a backlog clears in order and nothing ages out of the window
        for r in results:
            r["items"].sort(key=lambda i: i["date"])
        heard = g.add_audio(results, media / "audio", per_run=args.max_audio)
    log_new(media, "captions", results, had_caps)
    log_new(media, "audio", results, had_audio)

    errors = host_errors + [f"{r['name']}: {e}" for r in results for e in r["errors"]]
    print(f"consensus_media {dt.datetime.now():%Y-%m-%d %H:%M}: "
          f"audio {json.dumps(heard)}; captions {json.dumps(caps)}; {len(errors)} errors")
    for e in errors[:20]:
        print(f"  {e}")
    # a refusal or a missing package is a state to report, not a failed task
    return 0


def status(args) -> int:
    media = Path(args.store).expanduser() / g.MEDIA_DIR
    for kind in ("audio", "captions"):
        files = sorted((media / kind).glob("*.txt"), key=lambda p: p.stat().st_mtime) \
            if (media / kind).is_dir() else []
        size = sum(p.stat().st_size for p in files)
        newest = dt.datetime.fromtimestamp(files[-1].stat().st_mtime) if files else None
        print(f"{kind}: {len(files)} files, {size / 1e6:.1f} MB, newest {newest:%Y-%m-%d %H:%M}"
              if files else f"{kind}: nothing yet")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", default=os.environ.get("MARKETDATA_STORE", "~/code/marketdata_store"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="one pass: new podcast audio to text, a few captions")
    c.add_argument("--days", type=int, default=DAYS_BACK)
    c.add_argument("--max-audio", type=int, default=MAX_AUDIO)
    c.add_argument("--max-captions", type=int, default=MAX_CAPTIONS)
    c.add_argument("--pause", type=float, default=g.CAPTIONS_PAUSE * 2,
                   help="seconds between caption requests")
    c.add_argument("--no-audio", action="store_true")
    c.add_argument("--no-captions", action="store_true")
    c.add_argument("--only", help="comma-separated voice names (for a quick test)")
    c.set_defaults(fn=collect)
    s = sub.add_parser("status", help="what the store holds")
    s.set_defaults(fn=status)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
