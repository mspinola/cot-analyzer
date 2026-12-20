"""Retail social collector for the consensus snapshot's "Retail social" camp.

Reddit closed its Data API to new apps (no new access requests after Oct 31, 2026, all
public access ends March 2027) and keyless ``.json`` reads now return 403, so this reads
two free feeds that need no keys instead:

* **ApeWisdom** (apewisdom.io) counts ticker mentions and upvotes per subreddit over the
  trailing 24 hours. Polled once a day, seven snapshots make a week of Reddit attention.
* **StockTwits** lets posters tag a message Bullish or Bearish. Polling each watched
  symbol's stream a few times a day and keeping the tags gives a bull/bear lean per asset.

``collect()`` appends to a SQLite file; ``summarize()`` turns one week of it into a dict the
weekly snapshot job folds into ``consensus/<week>.json`` (stance rows, camp bullets, a
details table). Stdlib only, so it runs from any python3 on the VPS.

docs/retail-social.md has the setup and the cron lines.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import sqlite3
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

USER_AGENT = "consensus-tracker/0.1 (personal research; weekly summary)"

# ApeWisdom filter names (the subreddit as ApeWisdom spells it).
WSB = "wallstreetbets"
SUBREDDITS = [WSB, "stocks", "investing", "options", "StockMarket"]
APE_URL = "https://apewisdom.io/api/v1.0/filter/{sub}/page/{page}"
APE_PAGES = 2  # 100 tickers a page; the long tail is noise

# StockTwits symbol -> consensus asset (the `asset` names the snapshot's stances use).
ST_SYMBOLS = {
    "SPY": "US equities", "QQQ": "US equities", "IWM": "US equities",
    "NVDA": "AI / semis", "SMH": "AI / semis", "SOXL": "AI / semis",
    "GLD": "Gold", "TLT": "Treasuries", "UUP": "US dollar",
    "USO": "Oil", "BTC.X": "Bitcoin", "IBIT": "Bitcoin",
}
ST_URL = "https://api.stocktwits.com/api/2/streams/symbol/{sym}.json"
ST_PAGES = 3  # 30 messages a page; unauthenticated limit is about 200 requests an hour

# Reddit tickers -> consensus asset, for "where is Reddit's attention". Unlisted tickers
# count as single stocks.
TICKER_ASSET = {
    **{t: "US equities" for t in ("SPY", "VOO", "QQQ", "IWM", "VTI", "TQQQ", "SQQQ", "UPRO",
                                   "SPXL", "SPXU", "SPXS", "DIA")},
    **{t: "AI / semis" for t in ("NVDA", "AMD", "MU", "AVGO", "TSM", "SMH", "SOXX", "SOXL",
                                  "SOXS", "ASML", "INTC", "MRVL", "ARM", "SMCI", "NVDL",
                                  "NVDS", "CRWV", "NBIS")},
    **{t: "Gold" for t in ("GLD", "IAU", "GDX", "GDXJ", "NEM", "AEM", "SLV")},
    **{t: "Bitcoin" for t in ("IBIT", "MSTR", "BITO", "COIN", "FBTC")},
    **{t: "Treasuries" for t in ("TLT", "TMF", "TBT", "IEF", "SGOV", "BIL")},
    **{t: "Oil" for t in ("USO", "XLE", "XOM", "CVX", "OXY")},
}

# ApeWisdom matches words as tickers. These are slang or plain words far more often than
# the company (DTE is "days to expiration", ET is Eastern time), so they are left out of
# every Reddit count.
NOISE_TICKERS = frozenset({"DTE", "ET", "ALL", "IT", "ON", "YOU", "A", "ARE", "FOR", "NOW"})
# Share classes of one company, counted as one ticker.
TICKER_ALIAS = {"GOOG": "GOOGL", "BRK.A": "BRK.B", "BRKA": "BRK.B", "BRKB": "BRK.B"}

# Leveraged ETF pairs: on Reddit, bull-ETF mentions vs bear-ETF mentions is the one lean
# a mention count carries.
LEVERED = {
    "US equities": (("TQQQ", "UPRO", "SPXL"), ("SQQQ", "SPXU", "SPXS")),
    "AI / semis": (("SOXL", "NVDL"), ("SOXS", "NVDS")),
}
LEVERED_MIN = 15  # fewer combined mentions in the week: no call

# StockTwits tags skew bullish (roughly two thirds Bullish in an ordinary week), so the
# neutral point is a net (bull - bear) / (bull + bear) of about +0.3, not 0.
ST_NEUTRAL_NET = 0.30
# A call needs a real sample: at least 100 tagged posts spread over at least 3 days, and a
# +/-2 needs 300. One day of posts swings with that day's tape, so it gets no call.
ST_MIN_TAGGED = 100
ST_MIN_DAYS = 3
ST_STRONG_TAGGED = 300
ST_BAND_NEUTRAL = 0.20  # within this of the neutral net: 0
ST_BAND_STRONG = 0.45   # beyond this (with ST_STRONG_TAGGED posts): +/-2

SCHEMA = """
CREATE TABLE IF NOT EXISTS ape (
    day TEXT, sub TEXT, ticker TEXT, name TEXT, rank INTEGER,
    mentions INTEGER, upvotes INTEGER, fetched_at TEXT,
    PRIMARY KEY (day, sub, ticker)
);
CREATE TABLE IF NOT EXISTS st (
    id INTEGER, symbol TEXT, created_at TEXT, sentiment TEXT,
    PRIMARY KEY (id, symbol)
);
"""


# --- fetching ---------------------------------------------------------------------------

def _get_json(url: str, tries: int = 3) -> dict | None:
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (404, 403):
                print(f"retail_social: {e.code} {url}")
                return None
            if attempt == tries - 1:
                print(f"retail_social: {e.code} {url}, giving up")
                return None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt == tries - 1:
                print(f"retail_social: {e!r} {url}, giving up")
                return None
        time.sleep(5 * (attempt + 1))
    return None


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path))
    con.executescript(SCHEMA)
    # The day a message was COLLECTED (UTC), added 2026-12-16. A quiet symbol's stream
    # returns posts from days ago, so the posts' own dates overstate how long collection
    # has run; the three-day rule counts these days instead. Rows from before the column
    # have NULL and count together as one day.
    if "fetched_day" not in {r[1] for r in con.execute("PRAGMA table_info(st)")}:
        con.execute("ALTER TABLE st ADD COLUMN fetched_day TEXT")
    return con


def store_ape(con, day: str, sub: str, results: list[dict], fetched_at: str) -> int:
    rows = [(day, sub, r["ticker"], html.unescape(r.get("name") or ""), r.get("rank"), int(r.get("mentions") or 0),
             int(r.get("upvotes") or 0), fetched_at) for r in results if r.get("ticker")]
    con.executemany("INSERT OR REPLACE INTO ape VALUES (?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def store_st(con, symbol: str, messages: list[dict], fetched_day: str | None = None) -> int:
    fetched_day = fetched_day or dt.datetime.now(dt.timezone.utc).date().isoformat()
    rows = []
    for m in messages:
        sent = ((m.get("entities") or {}).get("sentiment") or {}) or {}
        rows.append((int(m["id"]), symbol, m.get("created_at"), sent.get("basic"), fetched_day))
    before = con.total_changes
    con.executemany("INSERT OR IGNORE INTO st (id, symbol, created_at, sentiment, fetched_day) "
                    "VALUES (?,?,?,?,?)", rows)
    return con.total_changes - before


def collect(con, now: dt.datetime | None = None, fetch=_get_json,
            ape: bool = True, stocktwits: bool = True, pause: float = 1.0) -> dict:
    """One polling pass. ApeWisdom rows are keyed by UTC day, so a later run the same day
    replaces that day's snapshot; StockTwits messages are kept once by id."""
    now = now or dt.datetime.now(dt.timezone.utc)
    day, stamp = now.date().isoformat(), now.isoformat(timespec="seconds")
    counts = {"ape": 0, "st": 0}
    if ape:
        for sub in SUBREDDITS:
            for page in range(1, APE_PAGES + 1):
                data = fetch(APE_URL.format(sub=sub, page=page))
                if not data or not data.get("results"):
                    break
                counts["ape"] += store_ape(con, day, sub, data["results"], stamp)
                if page >= int(data.get("pages") or 1):
                    break
                time.sleep(pause)
    if stocktwits:
        for sym in ST_SYMBOLS:
            url, max_id = ST_URL.format(sym=sym), None
            for _ in range(ST_PAGES):
                data = fetch(url + (f"?max={max_id}" if max_id else ""))
                msgs = (data or {}).get("messages") or []
                if not msgs:
                    break
                new = store_st(con, sym, msgs, day)
                counts["st"] += new
                if new < len(msgs):  # reached messages an earlier run already kept
                    break
                max_id = min(int(m["id"]) for m in msgs) - 1
                time.sleep(pause)
    con.commit()
    return counts


# --- weekly summary ---------------------------------------------------------------------

def _window(week_end: dt.date) -> tuple[str, str]:
    return (week_end - dt.timedelta(days=6)).isoformat(), week_end.isoformat()


def reddit_mentions(con, week_end: dt.date) -> dict[str, dict]:
    """Ticker -> {name, mentions, upvotes, days, subs}: each day's 24h snapshot summed."""
    lo, hi = _window(week_end)
    out: dict[str, dict] = {}
    for day, sub, ticker, name, mentions, upvotes in con.execute(
            "SELECT day, sub, ticker, name, mentions, upvotes FROM ape "
            "WHERE day BETWEEN ? AND ?", (lo, hi)):
        if ticker in NOISE_TICKERS:
            continue
        ticker = TICKER_ALIAS.get(ticker, ticker)
        t = out.setdefault(ticker, {"name": name, "mentions": 0, "upvotes": 0,
                                    "days": set(), "subs": defaultdict(int)})
        t["mentions"] += mentions
        t["upvotes"] += upvotes
        t["days"].add(day)
        t["subs"][sub] += mentions
    return out


def snapshot_days(con, week_end: dt.date) -> int:
    lo, hi = _window(week_end)
    return con.execute("SELECT COUNT(DISTINCT day) FROM ape WHERE day BETWEEN ? AND ?",
                       (lo, hi)).fetchone()[0]


def stocktwits_tags(con, week_end: dt.date) -> dict[str, dict]:
    """Symbol -> {bull, bear, untagged, days} for messages posted in the week (UTC);
    days is the set of COLLECTION dates that brought in a tagged message (not the posts'
    own dates: a quiet symbol's first poll returns days-old posts)."""
    lo, hi = _window(week_end)
    out: dict[str, dict] = {s: {"bull": 0, "bear": 0, "untagged": 0, "days": set()}
                            for s in ST_SYMBOLS}
    for symbol, day, sent, n in con.execute(
            "SELECT symbol, COALESCE(fetched_day, 'before-2026-12-16') AS f, sentiment, "
            "COUNT(*) FROM st WHERE substr(created_at, 1, 10) BETWEEN ? AND ? "
            "GROUP BY symbol, f, sentiment", (lo, hi)):
        c = out.setdefault(symbol, {"bull": 0, "bear": 0, "untagged": 0, "days": set()})
        key = {"Bullish": "bull", "Bearish": "bear"}.get(sent, "untagged")
        c[key] += n
        if key != "untagged":
            c["days"].add(day)
    return out


def st_stance(bull: int, bear: int, days: int = 7) -> int | None:
    """-2..+2 from tagged counts, measured from StockTwits' usual bullish tilt."""
    n = bull + bear
    if n < ST_MIN_TAGGED or days < ST_MIN_DAYS:
        return None
    rel = (bull - bear) / n - ST_NEUTRAL_NET
    if abs(rel) < ST_BAND_NEUTRAL:
        return 0
    size = 2 if abs(rel) >= ST_BAND_STRONG and n >= ST_STRONG_TAGGED else 1
    return size if rel > 0 else -size


def levered_stance(bull: int, bear: int) -> int | None:
    """-2..+2 from bull-ETF vs bear-ETF mentions; bull ETFs usually dominate 2-3 to 1."""
    if bull + bear < LEVERED_MIN:
        return None
    share = bull / (bull + bear)
    if share >= 0.85:
        return 2
    if share >= 0.70:
        return 1
    if share > 0.50:
        return 0
    if share > 0.35:
        return -1
    return -2


LEAN = {2: "Bullish", 1: "Leaning bullish", 0: "Neutral", -1: "Leaning bearish", -2: "Bearish"}


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def _pct(x: float) -> str:
    return f"{x:+.0%}" if x else "0%"


# --- export ------------------------------------------------------------------------------

EXPORT_TABLES = {  # file name -> (query, header); whole tables, in a stable order
    "ape.csv": ("SELECT day, sub, ticker, name, rank, mentions, upvotes, fetched_at FROM ape "
                "ORDER BY day, sub, ticker",
                ["day", "sub", "ticker", "name", "rank", "mentions", "upvotes", "fetched_at"]),
    "stocktwits.csv": ("SELECT id, symbol, created_at, sentiment, fetched_day FROM st "
                       "ORDER BY symbol, id",
                       ["id", "symbol", "created_at", "sentiment", "fetched_day"]),
}


def export(con, out: str | Path) -> dict:
    """Write every collected row as CSV into OUT (the marketdata store's copy).

    Whole tables, rewritten each time, so the copy is complete on its own: the working DB
    can be rebuilt from it, and a backup that diffs CSV stores each day as a small change.
    Each file is written to ``<name>.tmp`` and renamed, so a sync that runs mid-write never
    carries half a file (the store's syncs skip ``*.tmp``)."""
    import csv

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, (query, header) in EXPORT_TABLES.items():
        tmp = out / (name + ".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            n = 0
            for row in con.execute(query):
                w.writerow(row)
                n += 1
        tmp.replace(out / name)
        counts[name] = n
    return counts


def from_export(folder: str | Path) -> sqlite3.Connection | None:
    """The exported CSV tables, loaded into a throwaway in-memory database, so a machine
    that only has the store's synced copy (the Mac) can run `summarize` for any week,
    finished or not. None when the folder does not hold both files."""
    import csv

    folder = Path(folder)
    files = {name: folder / name for name in EXPORT_TABLES}
    if not all(f.is_file() for f in files.values()):
        return None
    con = connect(":memory:")
    blank = lambda v: None if v == "" else v   # noqa: E731 - csv writes NULL as ""
    for name, table in (("ape.csv", "ape"), ("stocktwits.csv", "st")):
        header = EXPORT_TABLES[name][1]
        with files[name].open(newline="", encoding="utf-8") as f:
            rows = [tuple(blank(r.get(c)) for c in header) for r in csv.DictReader(f)]
        con.executemany(f"INSERT OR REPLACE INTO {table} ({', '.join(header)}) "
                        f"VALUES ({', '.join('?' * len(header))})", rows)
    return con


def newest(con) -> dict:
    """The latest day each feed reaches: {"ape": "YYYY-MM-DD" | None, "st": ...}. Says how
    fresh a synced copy is, since the store's export runs once a night."""
    return {"ape": con.execute("SELECT MAX(day) FROM ape").fetchone()[0],
            "st": con.execute("SELECT MAX(fetched_day) FROM st").fetchone()[0]}


def summarize(con, week_end: dt.date, top: int = 15) -> dict:
    """One week as consensus-snapshot fragments. Keys:

    * ``stances``: rows for the snapshot's ``stances`` list (group "Retail social").
    * ``bullets``: camp bullets for the retail box.
    * ``details``: tables for the folded "Details" section.
    * ``coverage``: what was read, for the coverage table and the note.
    """
    this = reddit_mentions(con, week_end)
    prev = reddit_mentions(con, week_end - dt.timedelta(days=7))
    days = snapshot_days(con, week_end)
    total = sum(t["mentions"] for t in this.values()) or 1

    ranked = sorted(this.items(), key=lambda kv: -kv[1]["mentions"])
    top_rows = []
    for ticker, t in ranked[:top]:
        before = prev.get(ticker, {}).get("mentions", 0)
        change = "new" if not before else _pct(t["mentions"] / before - 1)
        lead_sub = max(t["subs"], key=t["subs"].get)
        top_rows.append([ticker, t["name"] or "", f"{t['mentions']:,}",
                         f"{t['mentions'] / total:.1%}", change, f"r/{lead_sub}"])

    rising = []
    for ticker, t in this.items():
        before = prev.get(ticker, {}).get("mentions", 0)
        if t["mentions"] >= 50 and before and t["mentions"] >= 2 * before:
            rising.append((t["mentions"] / before, ticker, t["mentions"], before))
    rising.sort(reverse=True)

    by_asset: dict[str, int] = defaultdict(int)
    for ticker, t in this.items():
        by_asset[TICKER_ASSET.get(ticker, "Single stocks")] += t["mentions"]
    asset_rows = [[a, f"{n:,}", f"{n / total:.0%}"]
                  for a, n in sorted(by_asset.items(), key=lambda kv: -kv[1])]

    stances, lean_rows = [], []
    for asset, (bulls, bears) in LEVERED.items():
        b = sum(this.get(t, {}).get("mentions", 0) for t in bulls)
        s = sum(this.get(t, {}).get("mentions", 0) for t in bears)
        # Fewer than 3 days of snapshots: one day's chatter, no call (table or bullet).
        stance = levered_stance(b, s) if days >= 3 else None
        lean_rows.append(["Reddit, bull vs bear ETF mentions", asset,
                          f"{b:,} vs {s:,} over {_days(days)}", LEAN.get(stance, "Too few to call")])
        if stance is not None:
            stances.append({"source": "Reddit (WSB, r/stocks, r/investing)",
                            "group": "Retail social", "asset": asset, "stance": stance})

    tags = stocktwits_tags(con, week_end)
    per_asset: dict[str, list] = defaultdict(lambda: [0, 0, set()])
    parts: dict[str, list] = defaultdict(list)
    for sym, c in tags.items():
        a = per_asset[ST_SYMBOLS.get(sym, sym)]
        a[0] += c["bull"]
        a[1] += c["bear"]
        a[2] |= c["days"]
        if c["bull"] + c["bear"] >= 20:
            parts[ST_SYMBOLS.get(sym, sym)].append((sym, c["bull"] / (c["bull"] + c["bear"])))
    for asset, (bull, bear, st_days) in sorted(per_asset.items()):
        stance = st_stance(bull, bear, len(st_days))
        share = f"{bull / (bull + bear):.0%} bullish" if bull + bear else "no tags"
        # An asset's average can hide symbols that disagree (NVDA 84% with SMH 34%):
        # name them when they are 25 points or more apart.
        p = parts[asset]
        if len(p) > 1 and max(x for _, x in p) - min(x for _, x in p) >= 0.25:
            share += "; " + ", ".join(f"{s} {x:.0%}" for s, x in sorted(p))
        lean_rows.append(["StockTwits, tagged posts", asset,
                          f"{bull + bear:,} tagged over {_days(len(st_days))} ({share})",
                          LEAN.get(stance, "Too few to call")])
        if stance is not None:
            stances.append({"source": "StockTwits", "group": "Retail social",
                            "asset": asset, "stance": stance})

    # WallStreetBets is most of the volume, so show it apart from the investor subs.
    wsb, rest = defaultdict(int), defaultdict(int)
    for ticker, t in this.items():
        for sub, n in t["subs"].items():
            (wsb if sub == WSB else rest)[ticker] += n
    wsb_top = sorted(wsb.items(), key=lambda kv: -kv[1])[:10]
    rest_top = sorted(rest.items(), key=lambda kv: -kv[1])[:10]
    split_rows = [[str(i + 1),
                   *(wsb_top[i] if i < len(wsb_top) else ("", "")),
                   *(rest_top[i] if i < len(rest_top) else ("", ""))]
                  for i in range(max(len(wsb_top), len(rest_top)))]
    split_rows = [[r[0], r[1], f"{r[2]:,}" if r[2] != "" else "", r[3],
                   f"{r[4]:,}" if r[4] != "" else ""] for r in split_rows]

    bullets = []
    if wsb_top:
        others = ", ".join(f"r/{s}" for s in SUBREDDITS if s != WSB)
        bullets.append(
            f"WallStreetBets: {sum(wsb.values()) / total:.0%} of Reddit mentions, led by "
            + ", ".join(t for t, _ in wsb_top[:4]) + ". The investor subs ("
            + others + ") lead with " + ", ".join(t for t, _ in rest_top[:4]) + ".")
    if ranked:
        names = ", ".join(f"{t} {d['mentions'] / total:.0%}" for t, d in ranked[:5])
        bullets.append(f"Reddit attention: the top five tickers took {names} of "
                       f"{total:,} mentions across {len(SUBREDDITS)} subreddits.")
    if rising:
        bullets.append("Rising on Reddit: " + ", ".join(
            f"{t} ({n:,}, from {b:,})" for _, t, n, b in rising[:5]) + ".")
    for row in lean_rows:
        if not row[3].startswith(("Too few", "Neutral")) and row[1] in ("US equities", "AI / semis"):
            bullets.append(f"{row[0].split(',')[0]} on {row[1]}: {row[3].lower()} "
                           f"({row[2]}).")

    details = [
        {"title": "Reddit: most-mentioned tickers",
         "columns": ["Ticker", "Name", "Mentions", "Share", "vs last week", "Most in"],
         "rows": top_rows},
        {"title": "Reddit: WallStreetBets vs the investor subs",
         "columns": ["#", "WallStreetBets", "Mentions", "Other subs", "Mentions"],
         "rows": split_rows},
        {"title": "Reddit: attention by asset", "columns": ["Asset", "Mentions", "Share"],
         "rows": asset_rows},
        {"title": "Retail social lean", "columns": ["Read", "Asset", "Count", "Lean"],
         "rows": lean_rows},
    ]
    return {
        "week": week_end.isoformat(),
        "stances": stances,
        "bullets": bullets,
        "details": details,
        "coverage": {"reddit_days": days, "reddit_mentions": total if this else 0,
                     "stocktwits_tagged": sum(c["bull"] + c["bear"] for c in tags.values()),
                     "stocktwits_days": len(set().union(*(c["days"] for c in tags.values()))),
                     "subreddits": SUBREDDITS, "stocktwits_symbols": list(ST_SYMBOLS)},
        "sources": [{"label": "ApeWisdom (Reddit ticker mentions)", "url": "https://apewisdom.io/"},
                    {"label": "StockTwits", "url": "https://stocktwits.com/"}],
    }
