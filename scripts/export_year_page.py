"""Write the year page, one calendar year of the Nasdaq 100, as one static HTML file.

Reads QQQ and the small charts' ETFs from the marketdata store and the news notes from
components/nasdaq_news.py (components/year_page.py draws it). A market the store
cannot serve is named on stderr and left off; without QQQ nothing is written.

    PYTHONPATH=src .venv/bin/python scripts/export_year_page.py OUT.html --year 2026

The environment is the internals page's (scripts/publish_internals.sh sets it).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("COT_SKIP_BOOT_FETCH", "1")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="the HTML file to write")
    ap.add_argument("--year", type=int, default=None, help="default: the published year")
    args = ap.parse_args(argv)

    import marketdata

    import viz_config
    from components import market_internals_static, nasdaq_news, plot_colors, year_page

    def read(symbol):
        try:
            split = marketdata.get_bars(symbol, "split")
            got = year_page.year_of(split, args.year)
            if got:
                got = got._replace(total=year_page.change_with_dividends(
                    symbol, split, marketdata.get_bars(symbol, "total"), args.year))
        except Exception as e:  # noqa: BLE001
            print(f"export-year: {symbol} not read: {e}", file=sys.stderr)
            return None
        if got is None:
            print(f"export-year: {symbol} has no {args.year}, left out", file=sys.stderr)
        return got

    args.year = args.year or year_page.PUBLISHED
    colors = market_internals_static.page_colors(plot_colors.grid_colors(viz_config.get_palette()))
    qqq = read(year_page.SYMBOL)
    others = {s: y for s, _ in year_page.MARKETS if (y := read(s))}
    for symbol, y in others.items():
        if qqq and y.days[-1] != qqq.days[-1]:
            print(f"export-year: {symbol} ends {y.days[-1]}, QQQ {qqq.days[-1]}", file=sys.stderr)
    try:
        page = year_page.render(args.year, qqq, others, colors.bull, colors.bear,
                                     checked=nasdaq_news.checked_through())
    except ValueError as e:
        print(f"export-year: not written: {e}", file=sys.stderr)
        return 1
    Path(args.out).write_text(page, encoding="utf-8")
    print(f"export-year: wrote {args.out} (through {qqq.days[-1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
