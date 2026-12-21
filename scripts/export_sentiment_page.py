"""Write the sentiment page as one static HTML file, for sentiment.bluemagicai.com.

Reads the same stores the app does (marketdata for NAAIM, AAII and SPY, the cotmetrics
indexer for S&P 500 commercials), at every lookback the page toggles, and writes
`components.sentiment_static`'s page. Exits 1 without writing when any read is empty,
so a broken store never replaces the published page with an empty one.

Publishing is a separate step, dbmf-tracker's publish_pages.py (it adds the noindex tag,
robots.txt, the view beacon and GoatCounter, and pushes only when the page changed):

    ./scripts/publish_surveys.sh

Usage, from the repo root (run-local.sh's environment: the stores, COTMETRICS_PARAMS and
COT_VIZ_CONFIG; publish_surveys.sh sets it the same way):

    PYTHONPATH=src .venv/bin/python scripts/export_sentiment_page.py OUT.html
"""
from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("COT_SKIP_BOOT_FETCH", "1")   # no options/price fetch at indexer boot


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="the HTML file to write")
    args = ap.parse_args(argv)

    import viz_config
    from components import (
        aaii_allocation,
        aaii_say_do,
        aaii_votes,
        bofa_card,
        meisler_card,
        naaim_card,
        plot_colors,
        sentiment,
        sentiment_static,
        stax_card,
    )

    reads = {y: sentiment.build_read(lookback_years=y) for y in sentiment.LOOKBACK_YEARS}
    for years, read in reads.items():
        if read.awaiting:
            print(f"export-sentiment: {years}y read awaiting {', '.join(read.awaiting)}",
                  file=sys.stderr)
    naaim = naaim_card.read()
    if naaim is None:
        print("export-sentiment: no NAAIM, card left out", file=sys.stderr)
    votes = aaii_votes.read()
    if votes is None:
        # The page still goes up: the votes card is left out, and the read above names
        # AAII as awaiting if the whole series is missing.
        print("export-sentiment: no AAII vote split, card left out", file=sys.stderr)
    allocation = aaii_allocation.read()
    if allocation is None:
        print("export-sentiment: no AAII asset allocation, card left out", file=sys.stderr)
    say_do = aaii_say_do.read()
    if say_do is None:
        print("export-sentiment: no AAII say-against-do, card left out", file=sys.stderr)
    bofa = bofa_card.read()
    if bofa is None:
        print("export-sentiment: no BofA survey file, card left out", file=sys.stderr)
    stax = stax_card.read()
    if stax is None:
        print("export-sentiment: no Schwab STAX file, card left out", file=sys.stderr)
    meisler = meisler_card.read()
    if meisler is None:
        print("export-sentiment: no Meisler poll file, card left out", file=sys.stderr)
    palette = viz_config.get_palette()
    try:
        sentiment_static.write(args.out, reads, plot_colors.grid_colors(palette), palette,
                               votes=votes, allocation=allocation, naaim=naaim,
                               say_do=say_do, bofa=bofa, stax=stax,
                               meisler=meisler)
    except ValueError as e:
        print(f"export-sentiment: not written: {e}", file=sys.stderr)
        return 1
    last = reads[sentiment.DEFAULT_LOOKBACK].last
    print(f"export-sentiment: wrote {args.out} ("
          + ", ".join(f"{k} {v:%Y-%m-%d}" for k, v in last.items())
          + (f", naaim card {naaim.last:%Y-%m-%d}" if naaim is not None else "")
          + (f", aaii votes {votes.last:%Y-%m-%d}" if votes is not None else "")
          + (f", aaii allocation {allocation.last:%Y-%m}" if allocation is not None else "")
          + (f", bofa {bofa.last:%Y-%m}" if bofa is not None else "")
          + (f", stax {stax.last:%Y-%m}" if stax is not None else "")
          + (f", meisler {meisler.last:%Y-%m-%d}" if meisler is not None else "")
          + ")")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
