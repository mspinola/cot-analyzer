#!/usr/bin/env python3
"""Read Helene Meisler's weekly net spread off the bar chart she posted on 2026-12-20
(https://x.com/Chartfest1/status/2134599495610487070, "Sentiment Poll with S&P (net
sentiment)", 914 x 422 pixels as X serves it). Run once, on 2026-12-26, to write
`src/components/meisler_poll_chart.csv`; kept as the record of how those numbers were got.
The image is hers and is not in the repo: save it from the post to rerun this.

    python scripts/read_meisler_chart.py chart.png            # score against the typed polls
    python scripts/read_meisler_chart.py chart.png --write    # and rewrite the csv

**How.** The bars are one pixel wide in one flat blue, a week apart (2.28 px), on a value
axis whose gridlines sit at known rows: +60 at row 71, -50 at row 354, zero at 225, so a
pixel is 0.39 net points. The last bar is the poll of 2026-12-19 and the first is 344
weeks earlier; each blue column is the week nearest to it. A bar's height is its far end
from the zero row. Up and Down are 50 plus and minus half the net.

**How good.** The chart also shows the weeks typed in from X (`meisler_poll.csv`), so the
read is scored against them: 102 bars, mean absolute error 0.17 net points, 98% within 1,
worst 2.5 (2025-06-28). A week with no bar is a skipped poll, a net within about 0.4 of
zero, or a short bar under the S&P line; the image cannot say which, so it gets no row.
One bar (2023-02-04) ends under the S&P line and may be a point short.

Pillow and numpy are needed; neither is a dependency of the app.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
TYPED = REPO / "src" / "components" / "meisler_poll.csv"
OUT = REPO / "src" / "components" / "meisler_poll_chart.csv"
POST = "https://x.com/Chartfest1/status/2134599495610487070"
ROW_60, ROW_M50, ROW_ZERO = 71, 354, 225
COL_FIRST, COL_LAST = 36, 819
FIRST, LAST = pd.Timestamp("2020-05-16"), pd.Timestamp("2026-12-19")


def read_bars(image) -> pd.Series:
    """Net spread by Saturday, one value a blue column."""
    from PIL import Image
    a = np.array(Image.open(image).convert("RGB")).astype(int)
    if a.shape[:2] != (422, 914):
        raise SystemExit(f"{image}: {a.shape[1]} x {a.shape[0]}, not the 914 x 422 chart")
    r, b = a[..., 0], a[..., 2]
    blue = (b > 150) & (r < 125) & (b - r > 40)
    per_point = (ROW_M50 - ROW_60) / 110.0
    weeks = (LAST - FIRST).days // 7
    step = (COL_LAST - COL_FIRST) / weeks
    out = {}
    for x in np.nonzero(blue.any(0))[0]:
        rows = np.nonzero(blue[:, x])[0]
        up, down = rows[rows < ROW_ZERO], rows[rows > ROW_ZERO]
        net = ((ROW_ZERO - up.min() + 0.5) if len(up) >= len(down)
               else -(down.max() - ROW_ZERO + 0.5)) / per_point
        out[FIRST + pd.Timedelta(weeks=int(round((x - COL_FIRST) / step)))] = round(net, 1)
    return pd.Series(out, name="net").sort_index()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("image")
    ap.add_argument("--write", action="store_true", help=f"rewrite {OUT.name}")
    args = ap.parse_args(argv)
    net = read_bars(args.image)
    typed = pd.read_csv(TYPED, parse_dates=["date"]).set_index("date")
    err = (net - (typed["up"] - typed["down"])).dropna().abs()
    print(f"{len(net)} bars; against {len(err)} typed polls: mean abs error {err.mean():.2f}, "
          f"within 1 point {100 * (err <= 1).mean():.0f}%, worst {err.max():.1f} "
          f"({err.idxmax():%Y-%m-%d})")
    old = net[net.index < typed.index[0]]
    print(f"{len(old)} weeks before {typed.index[0]:%Y-%m-%d}")
    if args.write:
        up = (50 + old / 2).round(2)
        pd.DataFrame({"up": up, "down": (100 - up).round(2), "votes": "", "source": POST}
                     ).rename_axis("date").to_csv(OUT, lineterminator="\n")
        print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
