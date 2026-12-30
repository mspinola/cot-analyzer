"""The year page: one calendar year of the Nasdaq 100 on one page, for a link or a PDF.

QQQ's year in numbers, its daily candles with the news notes (`nasdaq_news.NOTES`) numbered
on them, its months, eight other markets' years as small charts, and the notes in full.
scripts/export_year_page.py writes it.

Everything is drawn here as SVG, with no script and no chart library, so the page prints as
it looks: "Save as PDF" is the browser's own print. A note is a number on the chart because
names would not be readable on a phone or in print; the number links to its note.

**ETF prices only.** The futures bars in the store are a licensed vendor's and this page is
public. Returns are on price: last year's final close to this year's latest, dividends left
out, which the page says. Nothing here claims that a story moved a price.
"""
from __future__ import annotations

import html
from datetime import date, timedelta
from typing import NamedTuple

from components import nasdaq_news as news
from components import sentiment_static as surveys

SYMBOL = "QQQ"
#: The year that is published, and the page's file beside the internals page.
PUBLISHED = 2026
FILE = f"year-{PUBLISHED}.html"
#: The page's title, before the year. The address does not carry it, so it can change.
NAME = "The Year on the Tape"
#: (symbol, name) of the small charts, in page order.
MARKETS = (("SPY", "S&P 500"), ("DIA", "Dow"), ("IWM", "Small caps"),
           ("EFA", "Stocks abroad"), ("GLD", "Gold"), ("USO", "Oil"),
           ("TLT", "Long Treasuries"), ("IBIT", "Bitcoin"))
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
BIG_DAY = 0.02
_esc = html.escape


class Year(NamedTuple):
    """One market's calendar year: its bars, and the close it started from."""
    base: float
    days: tuple          # YYYY-MM-DD
    open: tuple
    high: tuple
    low: tuple
    close: tuple

    @property
    def change(self):
        return self.close[-1] / self.base - 1


def year_of(frame, year):
    """`frame`'s `year` (Open/High/Low/Close on a date index), or None without both a bar in
    the year and a close before it."""
    if frame is None or frame.empty:
        return None
    frame = frame.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
    before, bars = frame[frame.index.year < year], frame[frame.index.year == year]
    if before.empty or bars.empty:
        return None
    return Year(float(before["Close"].iloc[-1]), tuple(d.strftime("%Y-%m-%d") for d in bars.index),
                *(tuple(float(v) for v in bars[c]) for c in ("Open", "High", "Low", "Close")))


def last_session(year):
    """The year's last regular US stock session, YYYY-MM-DD."""
    from components.macro_calendar import market_notes
    day, notes = date(year, 12, 31), market_notes(year)
    while day.weekday() > 4 or notes.get(day, (False, ""))[0]:
        day -= timedelta(days=1)
    return day.isoformat()


def moves(y):
    """Each session's change on the close before it."""
    prev = (y.base,) + y.close[:-1]
    return tuple(c / p - 1 for c, p in zip(y.close, prev))


def drawdown(y):
    """(change, peak day, trough day) of the largest fall between closes in the year, the
    close it started from included; the peak day is None when that is the peak."""
    peak, peak_day, worst = y.base, None, (0.0, None, None)
    for d, c in zip(y.days, y.close):
        if c > peak:
            peak, peak_day = c, d
        elif c / peak - 1 < worst[0]:
            worst = (c / peak - 1, peak_day, d)
    return worst


def streak(y):
    """(sessions, last day) of the longest run of higher closes, the first of equals."""
    run, best = 0, (0, None)
    for d, m in zip(y.days, moves(y)):
        run = run + 1 if m > 0 else 0
        if run > best[0]:
            best = (run, d)
    return best


def by_month(y):
    """((month number, change), ...), each month on the close before it."""
    out, base = [], y.base
    for i, d in enumerate(y.days):
        if i + 1 == len(y.days) or y.days[i + 1][:7] != d[:7]:
            out.append((int(d[5:7]), y.close[i] / base - 1))
            base = y.close[i]
    return tuple(out)


def notes_of(y):
    """The news notes on the year's sessions, oldest first."""
    held = set(y.days)
    return [n for n in news.NOTES if n.date in held]


def _pct(x, places=1):
    return f"{x * 100:+.{places}f}%".replace("-", "\u2212")


def _tone(x):
    return "up" if x > 0 else "dn" if x < 0 else ""


def _day(d, year=False):
    if d is None:
        return "the start of the year"
    t = date.fromisoformat(d)
    return f"{MONTHS[t.month - 1]} {t.day}" + (f", {t.year}" if year else "")


def tiles(y):
    m = moves(y)
    best, worst = max(range(len(m)), key=m.__getitem__), min(range(len(m)), key=m.__getitem__)
    top, bottom = max(range(len(m)), key=y.close.__getitem__), min(range(len(m)), key=y.close.__getitem__)
    fall, peak, trough = drawdown(y)
    run, end = streak(y)
    big = [x for x in m if abs(x) >= BIG_DAY]
    rows = [("Best day", _pct(m[best]), _day(y.days[best]), _tone(m[best])),
            ("Worst day", _pct(m[worst]), _day(y.days[worst]), _tone(m[worst])),
            ("Highest close", f"{y.close[top]:,.2f}", _day(y.days[top]), ""),
            ("Lowest close", f"{y.close[bottom]:,.2f}", _day(y.days[bottom]), ""),
            ("Biggest fall", _pct(fall), f"{_day(peak)} to {_day(trough)}" if trough else "none", _tone(fall)),
            (f"Days of {BIG_DAY:.0%} or more", str(len(big)),
             f"{sum(x > 0 for x in big)} up, {sum(x < 0 for x in big)} down", ""),
            ("Longest winning streak", f"{run} days", f"ended {_day(end)}" if end else "none", ""),
            ("Days higher", f"{sum(x > 0 for x in m)} of {len(m)}", f"{sum(x > 0 for x in m) / len(m):.0%} of sessions", "")]
    return '<div class="wt">' + "".join(
        f'<div class="wtile"><div class="k">{_esc(k)}</div><div class="v {tone}">{_esc(v)}</div>'
        f'<div class="s">{_esc(s)}</div></div>' for k, v, s, tone in rows) + "</div>"


def _month_starts(days):
    return [(i, int(d[5:7])) for i, d in enumerate(days) if i == 0 or days[i - 1][:7] != d[:7]]


W, H, LEFT, RIGHT, BOTTOM, R = 1140, 500, 8, 52, 24, 9.5


def _badges(y, notes, x, py):
    """[(note number, note, x, tip y, badge x, badge y)]: each number as near its session as
    the candles and the other numbers allow, over an up day or a high and under the rest."""
    at, m, placed = {d: i for i, d in enumerate(y.days)}, moves(y), []
    reach = int(R / (x(1) - x(0))) + 1
    for k, n in enumerate(notes, 1):
        i = at[n.date]
        way = -1 if (n.turn == news.HIGH if n.turn else m[i] > 0) else 1
        span = range(max(0, i - reach), min(len(y.days), i + reach + 1))
        edge = py(max(y.high[j] for j in span)) if way < 0 else py(min(y.low[j] for j in span))
        tip = py(y.high[i] if way < 0 else y.low[i]) + way * 4
        by, bx = edge + way * (R + 8), x(i)
        while any((bx - q[4]) ** 2 + (by - q[5]) ** 2 < (2 * R + 2) ** 2 for q in placed):
            by += way * 3
        placed.append((k, n, x(i), tip, bx, by))
    return placed


def chart(y, notes):
    """The year's candles with the numbered notes."""
    step = (W - LEFT - RIGHT) / len(y.days)
    lo, hi = min(y.low), max(y.high)
    pad = (hi - lo) * 0.24
    lo, hi = lo - pad, hi + pad

    def x(i):
        return LEFT + (i + 0.5) * step

    def py(v):
        return (hi - v) / (hi - lo) * (H - BOTTOM)

    out = [f'<svg class="wchart" viewBox="0 0 {W} {H}" role="group" aria-label="{SYMBOL} daily candles, with '
           f'{len(notes)} numbered news notes. Each number links to its note below.">']
    tick = next(t for t in (5, 10, 20, 25, 50, 100, 200) if (hi - lo) / t <= 9)
    v = (int(lo / tick) + 1) * tick
    while v < hi:
        if 8 < py(v) < H - BOTTOM - 6:
            out.append(f'<line class="g" x1="{LEFT}" x2="{W - RIGHT}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                       f'<text class="a" x="{W - RIGHT + 8}" y="{py(v) + 4:.1f}">{v:,}</text>')
        v += tick
    for i, mo in _month_starts(y.days):
        out.append(f'<text class="a" x="{LEFT + i * step:.1f}" y="{H - 5}">{MONTHS[mo - 1]}</text>')
    out.append(f'<line class="b" x1="{LEFT}" x2="{W - RIGHT}" y1="{py(y.base):.1f}" y2="{py(y.base):.1f}"/>')
    for cls, want in (("cu", True), ("cd", False)):
        wick, body = [], []
        for i, (o, h, low, c) in enumerate(zip(y.open, y.high, y.low, y.close)):
            if (c >= o) is not want:
                continue
            wick.append(f"M{x(i):.1f} {py(h):.1f}V{py(low):.1f}")
            top, tall = py(max(o, c)), max(0.8, abs(py(o) - py(c)))
            body.append(f"M{x(i) - step * 0.36:.1f} {top:.1f}h{step * 0.72:.1f}v{tall:.1f}h{-step * 0.72:.1f}z")
        out.append(f'<path class="{cls} w" d="{"".join(wick)}"/><path class="{cls}" d="{"".join(body)}"/>')
    marks = _badges(y, notes, x, py)
    out += [f'<line class="st" x1="{q[2]:.1f}" x2="{q[4]:.1f}" y1="{q[3]:.1f}" y2="{q[5]:.1f}"/>' for q in marks]
    for k, n, _, _, bx, by in marks:
        cls = "bd" + (" t" if n.turn else "") + (" q" if n.kind == news.STORY else "")
        out.append(f'<a href="#note-{k}" aria-label="Note {k}, {_day(n.date)}: {_esc(n.label)}"><g class="{cls}">'
                   f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{R}"/><text x="{bx:.1f}" y="{by + 3.8:.1f}">{k}</text></g></a>')
    return "".join(out) + "</svg>"


def month_bars(y):
    got = by_month(y)
    w, h, mid = 1140, 170, 0
    top, low = max(0.0, *(c for _, c in got)), min(0.0, *(c for _, c in got))
    scale = (h - 62) / ((top - low) or 1)
    mid = 22 + top * scale
    slot = w / 12
    out = [f'<svg class="wmonths" viewBox="0 0 {w} {h}" role="img" aria-label="{SYMBOL} by month: '
           + ", ".join(f"{MONTHS[m - 1]} {_pct(c)}" for m, c in got) + '">',
           f'<line class="b s" x1="0" x2="{w}" y1="{mid:.1f}" y2="{mid:.1f}"/>']
    for m, c in got:
        cx, tall = (m - 0.5) * slot, abs(c) * scale
        out.append(f'<rect class="{"cu" if c >= 0 else "cd"}" x="{cx - 24:.1f}" y="{mid - tall if c >= 0 else mid:.1f}" '
                   f'width="48" height="{max(tall, 1):.1f}" rx="2"/>'
                   f'<text class="n" x="{cx:.1f}" y="{mid - tall - 7 if c >= 0 else mid + tall + 16:.1f}">{_pct(c)}</text>'
                   f'<text class="a m" x="{cx:.1f}" y="{h - 3}">{MONTHS[m - 1]}</text>')
    return "".join(out) + "</svg>"


def small(symbol, name, y):
    """One other market: its closes on its own scale, against the close it started from."""
    w, h = 260, 96
    lo, hi = min(*y.close, y.base), max(*y.close, y.base)
    step = w / max(1, len(y.close))

    def py(v):
        return 4 + (hi - v) / ((hi - lo) or 1) * (h - 22)

    line = "M" + "L".join(f"{(i + 0.5) * step:.1f} {py(c):.1f}" for i, c in enumerate(y.close))
    ticks = "".join(f'<text class="a" x="{i * step:.1f}" y="{h - 2}">{MONTHS[mo - 1]}</text>'
                    for i, mo in _month_starts(y.days) if mo in (1, 4, 7, 10))
    return (f'<div class="wsmall"><div class="h"><b>{_esc(name)}</b> <span>{_esc(symbol)}</span>'
            f'<em class="{_tone(y.change)}">{_pct(y.change)}</em></div>'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{_esc(name)}, {_esc(symbol)}: {_pct(y.change)} on the year, '
            f'closes between {min(y.close):,.2f} and {max(y.close):,.2f}">'
            f'<line class="b" x1="0" x2="{w}" y1="{py(y.base):.1f}" y2="{py(y.base):.1f}"/>'
            f'<path class="l" d="{line}"/>{ticks}</svg>'
            f'<div class="r">High {max(y.close):,.2f}, {_day(y.days[y.close.index(max(y.close))])}<br>'
            f'Low {min(y.close):,.2f}, {_day(y.days[y.close.index(min(y.close))])}</div></div>')


def note_list(y, notes):
    m = dict(zip(y.days, moves(y)))
    items = []
    for k, n in enumerate(notes, 1):
        tag = {news.HIGH: "High", news.LOW: "Low"}.get(n.turn, "")
        if n.kind == news.STORY:
            tag = f"{tag}, no headline" if tag else "No headline"
        items.append(f'<li id="note-{k}"><span class="no">{k}</span><div><time datetime="{n.date}">{_day(n.date)}</time> '
                     f'<em class="{_tone(m[n.date])}">{_pct(m[n.date])}</em> <b>{_esc(n.label)}</b>'
                     + (f' <span class="tag">{tag}</span>' if tag else "") + f'<p>{_esc(n.text)}</p></div></li>')
    return '<ol class="wnotes">' + "".join(items) + "</ol>"


STYLE = """
main { max-width: 1180px; }
h1.w { font-size: clamp(2rem, 6vw, 3.6rem); line-height: 1.05; margin: 6px 0 10px; color: var(--ink); font-weight: 700; letter-spacing: -0.02em; }
h1.w i { font-style: normal; color: var(--ticker); }
.wtop { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: end; gap: 8px 32px; margin-bottom: 18px; }
.wtop p { margin: 0; max-width: 44ch; line-height: 1.5; }
.wbig { text-align: right; }
.wbig b { display: block; font-size: clamp(2.6rem, 8vw, 4.6rem); line-height: 1; font-weight: 700; }
.wbar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; font-size: 0.82rem; }
.wbar a { color: var(--ink-2); }
.wbar button { background: var(--accent); color: var(--ink); border: 1px solid var(--line); border-radius: 4px; padding: 7px 14px; font: inherit; cursor: pointer; }
.wbar button:focus-visible, .wchart a:focus-visible circle { outline: 2px solid var(--ticker); outline-offset: 2px; }
.draft { white-space: nowrap; border: 1px solid var(--ticker); border-radius: 4px; padding: 1px 8px; color: var(--ink); }
.up { color: var(--wup); } .dn { color: var(--wdn); }
.wsec { margin: 26px 0 0; }
.wsec h2 { color: var(--ink); font-size: 1.15rem; font-weight: 600; margin: 0 0 2px; }
.wsec > p { margin: 0 0 10px; font-size: 0.85rem; line-height: 1.45; }
.wt { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.wtile, .wsmall, .wbox { background: var(--surface); border: 1px solid var(--line); border-radius: 6px; padding: 10px 14px; }
.wtile .k, .wtile .s { font-size: 0.78rem; }
.wtile .v { font-size: 1.5rem; font-weight: 600; margin: 2px 0; }
.wtile .v:not(.up, .dn) { color: var(--ink); }
.wbox { overflow-x: auto; }
.wbox svg, .wsmall svg { display: block; width: 100%; height: auto; }
svg text { font-family: var(--sans); }
svg .a { font-size: 11px; fill: var(--ink-2); } svg .m, svg .n { text-anchor: middle; } svg .n { font-size: 13px; fill: var(--ink); }
svg .g { stroke: rgba(255,255,255,0.06); } svg .b { stroke: var(--ink-2); stroke-opacity: 0.55; stroke-dasharray: 3 4; } svg .b.s { stroke-dasharray: none; }
svg .cu { fill: var(--wup); } svg .cd { fill: var(--wdn); }
svg .cu.w { stroke: var(--wup); fill: none; } svg .cd.w { stroke: var(--wdn); fill: none; }
svg .st { stroke: var(--ink-2); stroke-opacity: 0.7; } svg .l { fill: none; stroke: var(--ticker); stroke-width: 2; stroke-linejoin: round; }
.bd circle { fill: var(--surface); stroke: var(--ink-2); } .bd text { font-size: 10.5px; font-weight: 600; fill: var(--ink); text-anchor: middle; }
.bd.t circle { fill: var(--ink); stroke: var(--ink); } .bd.t text { fill: var(--page); }
.bd.q circle { stroke-dasharray: 3 2; } .bd.t.q circle { fill: var(--surface); stroke-width: 1.6; } .bd.t.q text { fill: var(--ink); }
.wgrid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.wsmall .h { display: flex; flex-wrap: wrap; gap: 0 6px; align-items: baseline; font-size: 0.85rem; margin-bottom: 6px; }
.wsmall b { color: var(--ink); font-weight: 600; white-space: nowrap; } .wsmall em { font-style: normal; font-weight: 600; font-size: 1.05rem; margin-left: auto; }
.wsmall .r { font-size: 0.72rem; margin-top: 6px; }
.wnotes { list-style: none; margin: 0; padding: 0; columns: 2; column-gap: 36px; font-size: 0.85rem; }
.wnotes li { break-inside: avoid; display: flex; gap: 10px; padding: 8px 6px; border-top: 1px solid var(--line); line-height: 1.4; }
.wnotes li:target { background: var(--wash); outline: 1px solid var(--ticker); }
.wnotes .no { flex: none; width: 22px; height: 22px; border: 1px solid var(--ink-2); border-radius: 50%; text-align: center; line-height: 20px; font-size: 0.72rem; font-weight: 600; color: var(--ink); }
.wnotes b { color: var(--ink); font-weight: 600; } .wnotes em { font-style: normal; } .wnotes p { margin: 2px 0 0; } .wnotes .tag { font-size: 0.72rem; }
.wfoot { margin-top: 24px; font-size: 0.78rem; line-height: 1.5; }
@media (max-width: 900px) { .wt, .wgrid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 700px) { .wnotes { columns: 1; } .wbig { text-align: left; } .wbox svg { min-width: 860px; } .wsmall svg .a { font-size: 18px; } }
@page { size: letter landscape; margin: 0; }
@media print {
  html, body { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  body { padding: 0; } main { max-width: none; } .wbar { display: none; }
  .sheet { break-after: page; padding: 30px 36px 24px; box-decoration-break: clone; -webkit-box-decoration-break: clone; } .sheet:last-child { break-after: auto; }
  .wt, .wgrid { grid-template-columns: repeat(4, 1fr); } .wsec:first-child { margin-top: 0; }
  .wnotes { columns: 2; font-size: 0.72rem; } .wnotes li { padding: 4px 4px; line-height: 1.3; }
  .wbox { overflow: visible; }
}
"""


def render(year, qqq, others, up, down, checked=None):
    """The page. `qqq` is the year's `Year`; `others` is {symbol: Year}, a market that could
    not be read left out. Raises ValueError without QQQ, so a bad read never makes a page."""
    if qqq is None:
        raise ValueError(f"no {SYMBOL} bars for {year}")
    notes, last = notes_of(qqq), qqq.days[-1]
    done = last >= last_session(year)
    held = [(s, name, others[s]) for s, name in MARKETS if others.get(s)]
    span = f"{_day(last, True)}"
    asof = f"News checked through {_day(max(checked, notes[-1].date) if checked else notes[-1].date, True)}. " if notes else ""
    title = f"{NAME} {year}"
    first, _, rest = NAME.partition(" ")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="The Nasdaq 100's {year}: the numbers, the news and the other markets.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap">
<style>
{surveys.base_css()}
:root {{ --wup: {up}; --wdn: {down}; }}
{STYLE}</style>
</head>
<body>
<main>
<div class="wbar"><a href="https://internals.bluemagicai.com/">← Market internals</a>
<button type="button" onclick="window.print()">Save as PDF</button></div>
<div class="sheet">
<div class="wtop"><div><h1 class="w">{first} <i>{rest}</i> {year}</h1>
<p>The Nasdaq 100's year through {SYMBOL}: the numbers, the news and what else moved.
{'' if done else f'<span class="draft">So far, through {span}</span>'}</p></div>
<div class="wbig"><b class="{_tone(qqq.change)}">{_pct(qqq.change)}</b>{SYMBOL}, {qqq.base:,.2f} to {qqq.close[-1]:,.2f}</div></div>
{tiles(qqq)}
<section class="wsec"><h2>The rest of the market</h2>
<p>Daily closes, each on its own scale. The dashed line is the last close of {year - 1}.</p>
<div class="wgrid">{"".join(small(*h) for h in held)}</div></section>
</div>
<div class="sheet">
<section class="wsec"><h2>The year and its news</h2>
<p>{SYMBOL}'s daily candles. Each number is a story in the list below. Filled numbers are highs and lows that
{SYMBOL} moved {news.SWING:.0%} or more away from. A dashed ring had no headline. The dashed line is the last close of {year - 1}.</p>
<div class="wbox">{chart(qqq, notes)}</div></section>
<section class="wsec"><h2>Month by month</h2>
<div class="wbox">{month_bars(qqq)}</div></section>
</div>
<div class="sheet">
<section class="wsec"><h2>The {len(notes)} stories</h2>
<p>{SYMBOL}'s move that day beside each. A note says what was in the air, not what caused the move.</p>
{note_list(qqq, notes)}</section>
<div class="wfoot">Prices through {span}. {asof}Price changes only: dividends are left out. Every market is shown
through an exchange-traded fund, which can differ from the market itself, oil most of all.
Context, not signal. internals.bluemagicai.com</div>
</div>
</main>
</body>
</html>
"""
