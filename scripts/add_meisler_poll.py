"""Add one Saturday's Helene Meisler poll to the marketdata store, by hand, the way AAII's
and NAAIM's provisional weeks are typed in (`marketdata-update --add-naaim-week`).

    python scripts/add_meisler_poll.py UP VOTES URL [--down DOWN] [--date YYYY-MM-DD]

    python scripts/add_meisler_poll.py 65.8 1660 https://x.com/Chartfest1/status/2134257487020798247

UP and DOWN are the shares X prints once the poll says "Final results"; DOWN defaults to
100 minus UP, which is what X prints for a two-answer poll. VOTES is the vote count. URL is
the poll post's link (the address bar on the post, or Share > Copy link; any ?s=... tail
is dropped). --date is the poll's Saturday, by default the latest Saturday on or before
today, so a Sunday or Monday entry needs none.

The live file is `social/meisler_poll/polls.csv` under $MARKETDATA_STORE (or --store). The
first entry seeds it with the history in `src/components/meisler_poll.csv`. The
whole new file is checked before it replaces the old one, so a bad row writes nothing:
Saturdays only, one row each, the shares adding to 100 (within X's rounding), a link to a
@Chartfest1 post not already in the file. Re-adding a Saturday with the same numbers
changes nothing; with other numbers it is refused, and the row is fixed in the file by
hand. Exit code 0 when added or already there, 1 when refused.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# Stdlib only, so the Windows box's marketdata venv runs it without the app's packages.
# These three match `components.meisler_card` (a test holds them together).
SEED = REPO / "src" / "components" / "meisler_poll.csv"
STORE_FILE = Path("social") / "meisler_poll" / "polls.csv"
COLUMNS = ("date", "up", "down", "votes", "source")
SATURDAY = 5
URL = re.compile(r"^https://(?:x|twitter)\.com/Chartfest1/status/(\d+)")


class Refused(ValueError):
    """The row or the file it would make is not right; nothing was written."""


def latest_saturday(today: dt.date | None = None) -> dt.date:
    today = today or dt.date.today()
    return today - dt.timedelta(days=(today.weekday() - SATURDAY) % 7)


def clean_url(url: str) -> str:
    m = URL.match(url.strip())
    if not m:
        raise Refused(f"{url!r} is not a link to a @Chartfest1 post "
                      "(https://x.com/Chartfest1/status/...)")
    return f"https://x.com/Chartfest1/status/{m.group(1)}"


def check(rows: list[dict]) -> None:
    """Raise Refused unless `rows` (oldest first) make a good file."""
    seen_dates, seen_urls = set(), set()
    last = None
    for r in rows:
        d = dt.date.fromisoformat(r["date"])
        if d.weekday() != SATURDAY:
            raise Refused(f"{d} is a {d:%A}; the poll is dated by its Saturday")
        if d in seen_dates:
            raise Refused(f"{d} is in the file twice")
        if last is not None and d < last:
            raise Refused(f"{d} comes after {last} in the file")
        up, down, votes = float(r["up"]), float(r["down"]), int(r["votes"])
        if not (0 <= up <= 100 and 0 <= down <= 100) or abs(up + down - 100) > 0.2:
            raise Refused(f"{d}: Up {up} and Down {down} do not add to 100")
        if votes <= 0:
            raise Refused(f"{d}: {votes} votes")
        if r["source"] in seen_urls:
            raise Refused(f"{d}: {r['source']} is already the link of another Saturday")
        seen_dates.add(d), seen_urls.add(r["source"])
        last = d


def read_rows(path: Path) -> list[dict]:
    import csv
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if rows and set(COLUMNS) - set(rows[0]):
        raise Refused(f"{path} lacks the columns {', '.join(COLUMNS)}")
    return rows


def write_rows(path: Path, rows: list[dict]) -> None:
    import csv
    tmp = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(COLUMNS), lineterminator="\n")
        w.writeheader()
        w.writerows({k: r[k] for k in COLUMNS} for r in rows)
    os.replace(tmp, path)


def add(up: float, votes: int, url: str, *, down: float | None = None,
        date: dt.date | None = None, store: str | Path | None = None,
        today: dt.date | None = None) -> str:
    """Add one poll to the store file and say what was done. Raises Refused."""
    store = store or os.environ.get("MARKETDATA_STORE")
    if not store:
        raise Refused("no store: set MARKETDATA_STORE or pass --store")
    path = Path(store).expanduser() / STORE_FILE
    date = date or latest_saturday(today)
    up = round(float(up), 1)
    down = round(100 - up, 1) if down is None else round(float(down), 1)
    row = {"date": date.isoformat(), "up": f"{up:.1f}", "down": f"{down:.1f}",
           "votes": str(int(votes)), "source": clean_url(url)}
    seeded = not path.is_file()
    if seeded:
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SEED, path)
    rows = read_rows(path)
    for r in rows:
        if r["date"] == row["date"]:
            same = (float(r["up"]), float(r["down"]), int(r["votes"]), r["source"]) == \
                (up, down, int(votes), row["source"])
            if same:
                return f"{date} is already in {path} with these numbers; nothing to add"
            raise Refused(f"{date} is already in {path} as Up {r['up']}, Down {r['down']}, "
                          f"{r['votes']} votes. Fix that row by hand if it was wrong.")
    new = sorted(rows + [row], key=lambda r: r["date"])
    check(new)
    write_rows(path, new)
    net = up - down
    return (f"{'seeded ' + str(path) + ' with the history, then ' if seeded else ''}"
            f"added {date}: Up {up:.1f}, Down {down:.1f} (net {net:+.1f}), "
            f"{int(votes):,} votes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("up", type=float, help="the Up share, in percent, e.g. 65.8")
    ap.add_argument("votes", type=lambda s: int(s.replace(",", "")),
                    help="the vote count, e.g. 1660 or 1,660")
    ap.add_argument("url", help="the poll post's link")
    ap.add_argument("--down", type=float, help="the Down share (default 100 minus Up)")
    ap.add_argument("--date", type=dt.date.fromisoformat,
                    help="the poll's Saturday (default the latest Saturday)")
    ap.add_argument("--store", default=os.environ.get("MARKETDATA_STORE"),
                    help="the marketdata store (default $MARKETDATA_STORE)")
    args = ap.parse_args(argv)
    try:
        print("meisler poll: " + add(args.up, args.votes, args.url, down=args.down,
                                     date=args.date, store=args.store))
    except (Refused, ValueError) as e:
        print(f"meisler poll: not added: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
