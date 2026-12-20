#!/usr/bin/env python3
"""Collect and summarize retail social sentiment for the weekly consensus snapshot.

Two subcommands (docs/retail-social.md has the cron lines and the reasoning):

    scripts/retail_social.py collect                 # one polling pass, appends to the DB
    scripts/retail_social.py collect --only ape      # just ApeWisdom (Reddit mentions)
    scripts/retail_social.py summarize               # the week ending today, to stdout
    scripts/retail_social.py summarize --week 2026-12-16 --out DIR   # DIR/2026-12-16.json
    scripts/retail_social.py export --out DIR        # DIR/ape.csv, DIR/stocktwits.csv

The DB is RETAIL_SOCIAL_DB, default ~/.local/share/consensus/retail_social.sqlite. It holds
third-party data, so it stays out of this public repo. Stdlib only: any python3 runs this.
On the Windows producer the DB sits under the marketdata store's unsynced _raw/ and
`export` and `summarize` write into the store's social/retail_social/ folder, which the
store's sync carries to the Mac (docs/retail-social.md).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import retail_social as rs  # noqa: E402

DEFAULT_DB = Path.home() / ".local/share/consensus/retail_social.sqlite"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=os.environ.get("RETAIL_SOCIAL_DB", str(DEFAULT_DB)))
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="one polling pass")
    c.add_argument("--only", choices=["ape", "stocktwits"])
    s = sub.add_parser("summarize", help="one week as snapshot fragments (JSON)")
    s.add_argument("--week", help="week-end date YYYY-MM-DD (default: today, UTC)")
    s.add_argument("--out", help="directory to write <week>.json into (default: stdout)")
    e = sub.add_parser("export", help="every collected row as CSV, for the marketdata store")
    e.add_argument("--out", required=True, help="directory for ape.csv and stocktwits.csv")
    args = ap.parse_args(argv)

    con = rs.connect(args.db)
    if args.cmd == "collect":
        counts = rs.collect(con, ape=args.only in (None, "ape"),
                            stocktwits=args.only in (None, "stocktwits"))
        print(f"retail_social: {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M}Z "
              f"ape rows {counts['ape']}, new stocktwits messages {counts['st']}")
        return 0
    if args.cmd == "export":
        counts = rs.export(con, args.out)
        print("retail_social: exported " + ", ".join(f"{k} {v} rows" for k, v in counts.items()))
        return 0

    week = (dt.date.fromisoformat(args.week) if args.week
            else dt.datetime.now(dt.timezone.utc).date())
    text = json.dumps(rs.summarize(con, week), indent=1, ensure_ascii=False)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{week.isoformat()}.json").write_text(text + "\n", encoding="utf-8")
        print(out / f"{week.isoformat()}.json")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
