"""Collect the headline numbers of BofA's monthly Global Fund Manager Survey into the
marketdata store, from MaceNews's write-up of each survey.

    python scripts/collect_bofa_fms.py [--store DIR] [--since YYYY-MM-DD]
    python scripts/collect_bofa_fms.py --seed        # rewrite the repo's history file

**Where it reads.** The survey goes to BofA's clients only, and BofA publishes no history.
MaceNews (Vicki Schmelzer) has written up every survey since December 2019 in the same
plain prose: average cash, the net share overweight global stocks, the net shares looking
for stronger growth and higher inflation, the most crowded trades and the biggest tail
risks, each with its share of the panel. The site is WordPress, and its REST API
(`/wp-json/wp/v2/posts?search=...`) serves each post's full text to a script that says who
it is; one request a run, or a few for --seed. Reuters, CNBC and Bloomberg report the same
survey but less of it and behind paywalls or bot checks, so they are not read.

**What it keeps.** One row a month (the columns of `src/components/bofa_fms.csv`): the
survey month (the month it was published in, mid-month), the publish date, the dates the
survey was taken, cash (% of assets), equities, growth and inflation (net %, positive for
overweight / stronger / higher, negative for underweight / weaker / lower), the most
crowded trade and the top tail risk with the share naming each ("A; B" when two tie), and
the article. Each number is read from the first sentence that states it for the survey's
own month: a sentence that leads with another month ("In November, a net ...", "Last
month", "Back in April") is a comparison and is passed over.

**Merging.** A month's article wins over what the file held, field by field; a field it
does not state (blank) keeps the old value, so a value typed in by hand stays. A changed
number is printed. A month with no article of its own (March and October 2020, January
2026) keeps the row typed in from the next article's comparisons.

**Where it writes.** `social/bofa_fms/fms.csv` under $MARKETDATA_STORE (or --store), seeded
on the first run from `src/components/bofa_fms.csv`. The whole new file is checked before
it replaces the old one. `--seed` reads every article since 2019 and writes the repo's file
instead: that is how the history was backfilled (and then checked by hand, see the card).

Stdlib only, so the Windows box's marketdata venv runs it. Exit code 0 when the file is
current (changed or not), 1 when MaceNews could not be read or the newest article could
not be parsed.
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
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# These three match `components.bofa_card` (a test holds them together).
SEED = REPO / "src" / "components" / "bofa_fms.csv"
STORE_FILE = Path("social") / "bofa_fms" / "fms.csv"
COLUMNS = ("month", "published", "survey_start", "survey_end", "cash", "equities", "growth",
           "inflation", "crowded", "crowded_pct", "tail_risk", "tail_risk_pct", "source")
#: Fields an article must give, or it is not a survey write-up we can read.
REQUIRED = ("cash", "equities")

API = "https://macenews.com/wp-json/wp/v2/posts"
#: MaceNews's server refuses a request with no user agent, and one that pretends to be a
#: browser; it serves one that names itself.
UA = "cot-analyzer bofa-fms collector (python urllib)"
#: The first write-up on the site.
FIRST = dt.date(2019, 12, 1)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}

NUM = r"(-?\d{1,3}|" + "|".join(WORDS) + r")(?:%| percent)"
#: "a net 51% of portfolio managers were overweight global equities"
EQUITIES = re.compile(r"net (?:of )?(?:only )?" + NUM + r"[^.]{0,60}?\b(over|under)weight"
                      r" (?:in )?(?:global )?(?:equities|stocks)", re.I)
#: "Cash levels fell to 3.5% of assets", "Average cash balances were 4.0% in May"
CASH = re.compile(r"\bcash (?:levels?|balances?|holdings?)\b[^.%]{0,70}?(\d\.\d)%", re.I)
#: "a net 25% of investors looked for weaker economic growth", "a net 29% of investors
#: polled looked for global growth to improve"
GROWTH = re.compile(r"net (?:of )?(?:only )?" + NUM + r"[^.]{0,90}?(?:"
                    r"\b(stronger|weaker|better|worse)\b[^.]{0,30}?(?:growth|economy)"
                    r"|(?:growth|economy)[^.]{0,30}?\b(improve|strengthen|weaken|deteriorate)"
                    r"|\b(strength)\b)", re.I)
#: "a net 47% ... looked for lower inflation", "a net 43% of managers looking for global
#: inflation to rise", "a net 14% ... lower global consumer price inflation"
INFLATION = re.compile(r"net (?:of )?(?:only )?" + NUM + r"[^.]{0,70}?(?:"
                       r"\b(higher|lower|rising|falling)\b[^.]{0,30}?(?:inflation|CPI|consumer prices)"
                       r"|(?:inflation|CPI)[^.]{0,20}?\b(rise|rising|fall|falling|increase|decline)\b)",
                       re.I)
#: The same without "net", as some months print it: "27% of portfolio managers looked for
#: weaker economic growth".
GROWTH_PLAIN = re.compile(r"\b" + NUM + r"(?: percent)? of (?:portfolio |fund )?(?:managers|investors|"
                          r"those polled)[^.]{0,40}?\b(stronger|weaker)\b[^.]{0,30}?(?:growth|economy)",
                          re.I)
UP = {"stronger", "better", "improve", "strengthen", "strength", "higher", "rising", "rise",
      "increase", "over"}
#: The keyword before each list, and its first item: “Long US dollar” (25% of those polled).
CROWDED = re.compile(r"most (?:over)?crowded", re.I)
TAIL = re.compile(r"tail risks?", re.I)
ITEM = re.compile(r"[“\"]+\s*([^“”\"(]{2,80}?)\s*[”\"]*\s*,?\s*[”\"]*\s*\((?:net )?(\d{1,3})%")
#: "taken December 4 to December 10, 2026", "taken November 5-11 2021"
TAKEN = re.compile(r"taken (" + "|".join(MONTHS) + r") (\d{1,2})(?:st|nd|rd|th)?\s*"
                   r"(?:-|–|to)\s*(?:(" + "|".join(MONTHS) + r") )?(\d{1,2})\b")
OTHER_TIME = re.compile(r"\b(?:last month|a month ago|previous|prior|back in|background|"
                        r"compared|versus)\b", re.I)
#: Where a sentence ends: a stop, maybe a closing quote or bracket, then a capital; or a
#: list's closing bracket run straight into "In June, ..." with no stop.
BOUNDARY = re.compile(r"[.?!][”’\")]*\s+(?=[A-Z“\"])|\)\s*,?\s+(?=(?:In|Last|This)\b)")
#: "the highest since March 2022" dates a record, not the sentence.
SINCE = re.compile(r"\bsince (?:" + "|".join(MONTHS) + r")?\s*(?:(?:19|20)\d\d)?", re.I)


#: Values the parser reads wrong in an old article, checked by hand against the article
#: and the next month's: (month, column) -> value. Applied after parsing.
CORRECTIONS = {
    # "a net 2% of those polled (47% stronger/49% weaker) looking for growth to weaken"
    ("2020-04", "growth"): "-2",
    # The list opens without a quote mark: Long Oil/Commodities” (28% of those polled)
    ("2022-05", "crowded"): "Long Oil/Commodities", ("2022-05", "crowded_pct"): "28",
    # "the top two biggest “tail risks” were tied, with 37% each ... that, “A” and “B”"
    ("2024-12", "tail_risk"): "Global trade war triggers recession; Inflation causes Fed to hike",
    ("2024-12", "tail_risk_pct"): "37",
}


class Refused(ValueError):
    """An article or the file it would make is not right; nothing was written."""


def text(body: str) -> str:
    """A post body as one line of plain text ("2<sup>nd</sup>" as "2nd")."""
    body = re.sub(r"<sup>\s*(st|nd|rd|th)\s*</sup>", r"\1", body, flags=re.I)
    body = re.sub(r"<[^>]+>", " ", body)
    body = re.sub(r"\b(\d) (st|nd|rd|th)\b", r"\1\2", html.unescape(body))
    return re.sub(r"\s+", " ", body).strip()


def number(word: str) -> int:
    return WORDS[word.lower()] if word.lower() in WORDS else int(word)


def lead(t: str, at: int) -> str:
    """The text from the start of the sentence holding `at` up to `at`."""
    window = t[max(0, at - 400):at + 1]  # one past `at`, for the lookahead
    ends = [m.end() for m in BOUNDARY.finditer(window)]
    return window[ends[-1] if ends else 0:-1]


def own_month(t: str, at: int, published: dt.date) -> bool:
    """True when the sentence leading up to `at` is about the survey's own month: it names
    no other month, no year but this one or the next, and no other time ("last month",
    "back in", "compared")."""
    before = SINCE.sub(" ", lead(t, at))
    names = [m for i, m in enumerate(MONTHS)
             if i != published.month - 1 and re.search(rf"\b{m}\b", before)]
    years = {int(y) for y in re.findall(r"\b((?:19|20)\d\d)\b", before)}
    return (not names and not OTHER_TIME.search(before)
            and years <= {published.year, published.year + 1})


def first_own(rx: re.Pattern, t: str, published: dt.date):
    for m in rx.finditer(t):
        if own_month(t, m.start(), published):
            return m
    return None


def cash(t: str, published: dt.date) -> str:
    """Average cash from the first own-month sentence about cash levels: the first figure in
    it that is not dated to another month ("declined from 3.9% in January to 3.5% in
    February" is 3.5)."""
    own = MONTHS[published.month - 1]
    for m in CASH.finditer(t):
        if not own_month(t, m.start(), published):
            continue
        end = BOUNDARY.search(t, m.end())
        for f in re.finditer(r"(\d\.\d)%(?: of (?:assets|AUM)[^,.]*)?,?( in \w+)?",
                             t[m.start():end.start() if end else None]):
            dated = (f.group(2) or "").strip()[3:]
            if dated in MONTHS and dated != own:
                continue
            return f.group(1)
    return ""


def net(m: re.Match) -> int:
    """A signed net share from a GROWTH, INFLATION or EQUITIES match."""
    word = next(g for g in m.groups()[1:] if g)
    n = number(m.group(1))
    return n if word.lower() in UP else -n


def ranked(t: str, keyword: re.Pattern, published: dt.date) -> tuple[str, str]:
    """The first item and its share after the first own-month mention of `keyword` that
    has items; a tie at the top is "A; B"."""
    for k in keyword.finditer(t):
        if not own_month(t, k.start(), published):
            continue
        window = t[k.end():k.end() + 400]
        items = []
        for m in ITEM.finditer(window):
            if items and m.start() - items[-1][2] > 40:
                break
            name = m.group(1).strip(" ,“”\"")
            items.append((name[:1].upper() + name[1:], int(m.group(2)), m.end()))
        if not items or items[0][2] > 160:
            continue
        top = [i for i in items if i[1] == items[0][1]]
        return "; ".join(i[0] for i in top), str(items[0][1])
    return "", ""


def parse(post: dict) -> dict:
    """One MaceNews post as a row. Fields the article does not state are blank."""
    t = text(post["content"]["rendered"])
    published = dt.date.fromisoformat(post["date"][:10])
    row = dict.fromkeys(COLUMNS, "")
    row.update(month=f"{published:%Y-%m}", published=f"{published}", source=post["link"])
    row["cash"] = cash(t, published)
    if m := first_own(EQUITIES, t, published):
        row["equities"] = str(net(m))
    if m := first_own(GROWTH, t, published) or first_own(GROWTH_PLAIN, t, published):
        row["growth"] = str(net(m))
    if m := first_own(INFLATION, t, published):
        row["inflation"] = str(net(m))
    row["crowded"], row["crowded_pct"] = ranked(t, CROWDED, published)
    row["tail_risk"], row["tail_risk_pct"] = ranked(t, TAIL, published)
    m = TAKEN.search(t)
    # The survey is taken in the first half of its month, sometimes from the last days of
    # the month before; a footer naming any other dates was left over from an old article.
    if m and (MONTHS.index(m.group(1)) + 1 == published.month
              or (published.month - MONTHS.index(m.group(1)) - 1) % 12 == 1
              and int(m.group(2)) >= 25):
        start_m, mo = MONTHS.index(m.group(1)) + 1, published.month
        end_m = MONTHS.index(m.group(3)) + 1 if m.group(3) else start_m
        year = published.year - (start_m == 12 and mo == 1)
        try:
            row["survey_start"] = f"{dt.date(year, start_m, int(m.group(2)))}"
            row["survey_end"] = f"{dt.date(year + (end_m < start_m), end_m, int(m.group(4)))}"
        except ValueError:
            pass
    for (month, column), value in CORRECTIONS.items():
        if month == row["month"]:
            row[column] = value
    return row


def is_fms(post: dict) -> bool:
    title = html.unescape(post["title"]["rendered"])
    return bool(re.search(r"\b(?:BofA|BoA|Bank ?of ?America|BNK OF AMERICA)", title, re.I)
                and re.search(r"manager|mngr", title, re.I)) or bool(
        re.match(r"\s*fund manager survey", title, re.I))


def fetch(since: dt.date | None = None, opener=urllib.request.urlopen) -> list[dict]:
    """MaceNews posts about the survey, oldest first, published on or after `since`."""
    posts, page = [], 1
    while True:
        q = {"search": "fund manager survey", "per_page": 100, "page": page,
             "_fields": "id,date,link,title,content", "orderby": "date", "order": "asc"}
        if since:
            q["after"] = f"{since}T00:00:00"
        req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(q)}",
                                     headers={"User-Agent": UA, "Accept": "application/json"})
        with opener(req, timeout=60) as r:
            batch = json.load(r)
            pages = int(r.headers.get("X-WP-TotalPages") or 1)
        posts += [p for p in batch if is_fms(p)]
        if page >= pages:
            return posts
        page += 1


def read_articles(posts: list[dict], log=print) -> list[dict]:
    """Parse `posts`; one row a month. A post without the required fields is skipped when
    another post of its month parsed (a chart post), else refused."""
    by_month: dict[str, list[dict]] = {}
    for p in posts:
        row = parse(p)
        by_month.setdefault(row["month"], []).append(row)
    rows = []
    for month, found in sorted(by_month.items()):
        good = [r for r in found if all(r[k] for k in REQUIRED)]
        if not good:
            missing = ", ".join(k for k in REQUIRED if not found[0][k])
            raise Refused(f"{month}: no {missing} in {found[0]['source']}")
        rows.append(good[0])
        blank = [k for k in COLUMNS if not good[0][k]]
        if blank:
            log(f"fms: {month}: not stated: {', '.join(blank)}")
    return rows


def check(rows: list[dict]) -> None:
    """Raise Refused unless `rows` (oldest first) make a good file: one row a month without
    gaps, cash and equities on every row, every number in range, each row sourced."""
    if not rows:
        raise Refused("no rows")
    first = dt.date.fromisoformat(rows[0]["month"] + "-01")
    for i, r in enumerate(rows):
        want = dt.date(first.year + (first.month - 1 + i) // 12, (first.month - 1 + i) % 12 + 1, 1)
        if r["month"] != f"{want:%Y-%m}":
            raise Refused(f"months not one a month at {r['month']} (expected {want:%Y-%m})")
        if not all(r[k] for k in REQUIRED):
            raise Refused(f"{r['month']}: no cash or equities")
        if not 1.5 <= float(r["cash"]) <= 9:
            raise Refused(f"{r['month']}: cash {r['cash']} out of range")
        for k in ("equities", "growth", "inflation"):
            if r[k] and not -100 <= int(r[k]) <= 100:
                raise Refused(f"{r['month']}: {k} {r[k]} out of range")
        for name, pct in (("crowded", "crowded_pct"), ("tail_risk", "tail_risk_pct")):
            if bool(r[name]) != bool(r[pct]) or (r[pct] and not 1 <= int(r[pct]) <= 100):
                raise Refused(f"{r['month']}: {name} {r[name]!r} at {r[pct]!r}")
        if not r["source"].startswith("https://"):
            raise Refused(f"{r['month']}: no source link")


def merge(old: list[dict], new: list[dict], log=print) -> list[dict]:
    """`old` with every article's row applied, field by field: a stated field wins, a blank
    one keeps the old value."""
    rows = {r["month"]: dict(r) for r in old}
    for n in new:
        have = rows.setdefault(n["month"], dict.fromkeys(COLUMNS, ""))
        changed = []
        for k in COLUMNS:
            if not n[k] or n[k] == have[k]:
                continue
            if have[k] and k not in ("source", "published", "survey_start", "survey_end"):
                changed.append(f"{k} {have[k]} -> {n[k]}")
            have[k] = n[k]
        if changed:
            log(f"fms: {n['month']} changed: {'; '.join(changed)}")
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


def collect(since, target: Path, base: Path, fetch=fetch, log=print) -> bool:
    articles = read_articles(fetch(since), log)
    rows = merge(read_csv(base) if base.exists() else [], articles, log)
    check(rows)
    changed = write_csv(target, rows)
    last = rows[-1]
    log(f"fms: {len(articles)} articles read, {len(rows)} months to {last['month']} "
        f"(cash {last['cash']}%, equities {last['equities']}); "
        f"{'written' if changed else 'unchanged'}: {target}")
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", help="marketdata store (default $MARKETDATA_STORE)")
    ap.add_argument("--since", type=dt.date.fromisoformat,
                    help="read articles published on or after this date (default: 70 days ago)")
    ap.add_argument("--seed", action="store_true",
                    help=f"rewrite {SEED.relative_to(REPO)} from every article since {FIRST:%Y-%m}")
    a = ap.parse_args(argv)
    if a.seed:
        since, target, base = a.since or FIRST, SEED, SEED
    else:
        store = a.store or os.environ.get("MARKETDATA_STORE")
        if not store:
            print("fms: no store (--store or MARKETDATA_STORE)", file=sys.stderr)
            return 1
        target = Path(store).expanduser() / STORE_FILE
        since = a.since or dt.date.today() - dt.timedelta(days=70)
        base = target if target.exists() else SEED
    try:
        collect(since, target, base)
    except (OSError, ValueError, KeyError) as e:  # Refused is a ValueError
        print(f"fms: not written: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
