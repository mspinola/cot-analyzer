"""Collect Schwab's monthly STAX releases into the marketdata store: the score, and the five
single stocks Schwab's clients bought most and the five they net sold.

    python scripts/collect_schwab_stax.py [--store DIR] [--years 2024 2025 ...]
    python scripts/collect_schwab_stax.py --seed         # rewrite the repo's history file

**Where it reads.** Schwab's press room (pressroom.aboutschwab.com) is a Q4 investor site.
Its pages sit behind a Cloudflare check that refuses scripts, but the JSON feed the pages
themselves call is served plainly, a year at a time, with each release's full text
(`bodyType=1`). Business Wire, which syndicates the same release, refuses scripts outright.
One request a year asked for; by default this year and last, so January's release of the
December score is found.

**What it keeps.** One row a month (`month,published,score,bought,sold,source`, the
columns of `src/components/schwab_stax.csv`). The month is the one before the release's
date, checked against the month the text names. The tickers are as printed, in the order
printed; a dual listing such as "GOOG/GOOGL" is kept as its first ticker. The "from" score
each release gives fills the month before when that month has no release of its own (the
launch release's November 2023). A month's own release wins over what the file held, and a
changed number is printed, so a restatement is seen.

**Where it writes.** `social/schwab_stax/stax.csv` under $MARKETDATA_STORE (or --store),
seeded on the first run from `src/components/schwab_stax.csv`. The whole new file is
checked before it replaces the old one. `--seed` writes the repo's file instead, from every
year since the launch: that is how the history was backfilled.

Stdlib only, so the Windows box's marketdata venv runs it. Exit code 0 when the file is
current (changed or not), 1 when the feed could not be read or parsed.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# These three match `components.stax_card` (a test holds them together).
SEED = REPO / "src" / "components" / "schwab_stax.csv"
STORE_FILE = Path("social") / "schwab_stax" / "stax.csv"
COLUMNS = ("month", "published", "score", "bought", "sold", "source")

SITE = "https://pressroom.aboutschwab.com"
FEED = (SITE + "/feed/PressRelease.svc/GetPressReleaseList?LanguageId=1&bodyType=1"
        "&pressReleaseDateFilter=3&categoryId=00000000-0000-0000-0000-000000000000"
        "&pageSize=-1&pageNumber=0&tagList=&includeTags=true&year={year}&excludeSelection=1")
#: The first release (January 2024, for December 2023).
FIRST_YEAR = 2024
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

# "(STAX) increased to 49.22 in November, up from its score of 48.37 in October" and, in
# the launch release, "STAX score for December 2023 reads 44.56, an increase from the
# November score of 43.64". Two-decimal numbers only, so a year is never read as a score.
SCORE = re.compile(r"STAX\)?.{0,60}?(\d{2}\.\d{2}).{0,20}?\b(" + "|".join(MONTHS) + r")\b"
                   r"|STAX score for (" + "|".join(MONTHS) + r") \d{4} reads (\d{2}\.\d{2})")
FROM = re.compile(r"from (?:its|the)\b.{0,30}?score of (\d{2}\.\d{2})")
BOUGHT = re.compile(r"Popular names bought by")
SOLD = re.compile(r"Names net sold by")
#: What follows the sold list: the boilerplate, or January's review of the year.
END = re.compile(r"About the STAX|\b\d{4} [Ii]n Review|The five most")
TICKER = re.compile(r"\(([A-Z][A-Z0-9]{0,5}(?:\.[A-Z])?)(?:/[A-Z.]+)?\)")
#: Wider than any company name between two tickers of one list.
LIST_GAP = 90


class Refused(ValueError):
    """A release or the file it would make is not right; nothing was written."""


def text(body: str) -> str:
    """A release body as one line of plain text."""
    body = re.sub(r"<style.*?</style>", " ", body, flags=re.S | re.I)
    body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(body)).strip()


def tickers(t: str, start: int, end: int | None = None) -> list[str]:
    """The tickers of one list, from `start` to `end`: consecutive "(XYZ)" with only a
    company name between them; the list ends at the first longer gap."""
    out, last = [], start
    for m in TICKER.finditer(t, start, len(t) if end is None else end):
        if m.start() - last > LIST_GAP:
            break
        out.append(m.group(1))
        last = m.end()
    return out


def parse(release: dict) -> dict:
    """One feed item as a row, plus "prior" (the score it gives the month before)."""
    t = text(release.get("Body") or "")
    published = dt.datetime.strptime(release["PressReleaseDate"][:10], "%m/%d/%Y").date()
    month = (published.replace(day=1) - dt.timedelta(days=1)).replace(day=1)
    m = SCORE.search(t)
    if not m:
        raise Refused(f"{published}: no STAX score in the text")
    score, named = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    if named != MONTHS[month.month - 1]:
        raise Refused(f"{published}: the text names {named}, expected {MONTHS[month.month - 1]}")
    prior = FROM.search(t, m.end())
    b, s = BOUGHT.search(t), SOLD.search(t)
    bought = tickers(t, t.index(":", b.end()) + 1, s.start() if s else None) if b else []
    end = END.search(t, s.end()) if s else None
    sold = tickers(t, t.index(":", s.end()) + 1, end.start() if end else None) if s else []
    link = release.get("LinkToDetailPage") or ""
    return {"month": f"{month:%Y-%m}", "published": f"{published:%Y-%m-%d}", "score": score,
            "bought": " ".join(bought), "sold": " ".join(sold),
            "source": SITE + link if link.startswith("/") else link,
            "prior": prior.group(1) if prior and prior.start() - m.end() < 80 else None}


def is_stax(release: dict) -> bool:
    return "Trading Activity Index" in release.get("Headline", "")


def fetch_year(year: int, opener=urllib.request.urlopen) -> list[dict]:
    req = urllib.request.Request(FEED.format(year=year),
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    with opener(req, timeout=60) as r:
        items = json.load(r).get("GetPressReleaseListResult") or []
    return [i for i in items if is_stax(i)]


def check(rows: list[dict]) -> None:
    """Raise Refused unless `rows` (oldest first) make a good file: one row a month without
    gaps, scores in range, five and five names or both blank, each row sourced."""
    months = [r["month"] for r in rows]
    if not rows:
        raise Refused("no rows")
    first = dt.date.fromisoformat(months[0] + "-01")
    for i, m in enumerate(months):
        want = dt.date(first.year + (first.month - 1 + i) // 12, (first.month - 1 + i) % 12 + 1, 1)
        if m != f"{want:%Y-%m}":
            raise Refused(f"months not one a month at {m} (expected {want:%Y-%m})")
    for r in rows:
        if not 20 <= float(r["score"]) <= 95:
            raise Refused(f"{r['month']}: score {r['score']} out of range")
        b, s = r["bought"].split(), r["sold"].split()
        if bool(b) != bool(s) or (b and (len(b) != 5 or len(s) != 5)):
            raise Refused(f"{r['month']}: {len(b)} bought and {len(s)} sold names")
        if not r["source"].startswith("https://"):
            raise Refused(f"{r['month']}: no source link")


def merge(old: list[dict], releases: list[dict], log=print) -> list[dict]:
    """`old` with every parsed release applied. A month's own release wins; a release's
    "from" score fills only a month that has nothing."""
    rows = {r["month"]: dict(r) for r in old}
    for new in sorted(releases, key=lambda r: r["month"]):
        new = dict(new)
        prior = new.pop("prior")
        have = rows.get(new["month"])
        if have and any(have[k] != new[k] and (k != "score" or float(have[k]) != float(new[k]))
                        for k in ("score", "bought", "sold")):
            log(f"stax: {new['month']} changed: {have['score']} {have['bought'] or '-'} / "
                f"{have['sold'] or '-'} -> {new['score']} {new['bought']} / {new['sold']}")
        rows[new["month"]] = new
        y, m = map(int, new["month"].split("-"))
        before = f"{y - (m == 1)}-{12 if m == 1 else m - 1:02d}"
        if prior and before not in rows:
            rows[before] = {"month": before, "published": "", "score": prior, "bought": "",
                            "sold": "", "source": new["source"]}
    return [rows[k] for k in sorted(rows)]


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return [{k: (r.get(k) or "") for k in COLUMNS} for r in csv.DictReader(f)]


def write_csv(path: Path, rows: list[dict]) -> bool:
    """Write `rows` to `path` (through a temporary file); False when nothing changed."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    if path.exists() and path.read_text(encoding="utf-8") == buf.getvalue():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8")
    os.replace(tmp, path)
    return True


def collect(years, target: Path, base: Path, fetch=fetch_year, log=print) -> bool:
    releases = []
    for y in years:
        releases += [parse(r) for r in fetch(y)]
    rows = merge(read_csv(base) if base.exists() else [], releases, log)
    check(rows)
    changed = write_csv(target, rows)
    last = rows[-1]
    log(f"stax: {len(releases)} releases read, {len(rows)} months to {last['month']} "
        f"({last['score']}); {'written' if changed else 'unchanged'}: {target}")
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", help="marketdata store (default $MARKETDATA_STORE)")
    ap.add_argument("--years", type=int, nargs="+", help="release years to read")
    ap.add_argument("--seed", action="store_true",
                    help=f"rewrite {SEED.relative_to(REPO)} from every year since {FIRST_YEAR}")
    a = ap.parse_args(argv)
    this = dt.date.today().year
    if a.seed:
        years, target, base = a.years or range(FIRST_YEAR, this + 1), SEED, SEED
    else:
        store = a.store or os.environ.get("MARKETDATA_STORE")
        if not store:
            print("stax: no store (--store or MARKETDATA_STORE)", file=sys.stderr)
            return 1
        target = Path(store).expanduser() / STORE_FILE
        years, base = a.years or (this - 1, this), target if target.exists() else SEED
    try:
        collect(years, target, base)
    except (OSError, ValueError, KeyError) as e:  # Refused is a ValueError
        print(f"stax: not written: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
