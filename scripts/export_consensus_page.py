"""Write the consensus snapshot site, one HTML file per week, for consensus.bluemagicai.com.

Reads consensus/*.json (or CONSENSUS_DIR) and writes `consensus_page`'s pages into OUT_DIR:
index.html for the newest week, week-YYYY-MM-DD.html for each older one. Exits 1 without
writing when there are no weeks, so the published site is never replaced by nothing.
Prints the file names, newest first, one per line, for publish_consensus.sh.

Publishing is a separate step, dbmf-tracker's publish_pages.py:

    ./scripts/publish_consensus.sh

Usage, from the repo root (needs no store and no params.yaml):

    PYTHONPATH=src .venv/bin/python scripts/export_consensus_page.py OUT_DIR
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", help="the directory to write the pages into")
    args = ap.parse_args(argv)

    import consensus_page
    if not consensus_page.weeks():
        print(f"export-consensus: no weeks in {consensus_page.data_dir()}, not written",
              file=sys.stderr)
        return 1
    for name in consensus_page.write_site(args.out_dir):
        print(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
