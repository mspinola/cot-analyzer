"""The year page: one calendar year of the Nasdaq 100 on one page, for a link or a PDF.

QQQ's year in numbers, ten other markets' years as small charts, QQQ's daily candles with
every news note (`nasdaq_news.NOTES`) named on them, and the notes in full.
scripts/export_year_page.py writes it.

Everything is drawn here as SVG, with no script and no chart library, so the page prints as
it looks: "Save as PDF" is the browser's own print. A label's number is its note in the list,
and it links there. `_labels` places the names: no two overlap and none covers a candle.

**ETF prices only.** The futures bars in the store are a licensed vendor's and this page is
public. Levels and daily moves are on price, last year's final close to this year's latest;
the large return figures are with dividends reinvested (`Year.total`). Nothing here
claims that a story moved a price.
"""
from __future__ import annotations

import html
import random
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
MARKETS = (("SPY", "S&P 500"), ("DIA", "Dow"), ("IWM", "Small caps"), ("EFA", "Stocks abroad"),
           ("UUP", "US dollar"), ("TLT", "Long Treasuries"), ("JNK", "Junk bonds"), ("GLD", "Gold"),
           ("USO", "Oil"), ("IBIT", "Bitcoin"))
#: Payouts the price vendor has not recorded, {symbol: {ex-date: dollars a share}}, from the
#: fund's own page. One the vendor has since recorded is ignored (`change_with_dividends`).
MISSED = {"UUP": {"2026-12-21": 0.71324}}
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
    total: float | None = None   # the year's change with dividends reinvested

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


def change_with_dividends(symbol, split, total, year):
    """The year's change with dividends reinvested: the store's `total` tier, plus any payout
    in MISSED the split frame `split` does not carry. None without both frames' year."""
    got = year_of(total, year)
    if got is None or year_of(split, year) is None:
        return None
    grown = 1 + got.change
    for day, paid in MISSED.get(symbol, {}).items():
        if day not in split.index or int(day[:4]) != year or split["Dividends"].get(day, 0) > 0:
            continue
        before = float(split["Close"][split.index < day].iloc[-1])
        grown /= 1 - paid / before
    return grown - 1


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


def returns(y):
    """The year's return as the one large figure: with dividends reinvested, which is what a
    holder earned. It is the price change, and says so, when the fund paid none or the
    dividends are not known. `price_line` then gives the price change in small text."""
    if y.total is None:
        label, x = "Price", y.change
    elif _paid(y):
        label, x = "With dividends", y.total
    else:
        label, x = "No dividends", y.change
    return f'<div class="ret"><span>{label}</span><b class="{_tone(x)}">{_pct(x)}</b></div>'


def _paid(y):
    return y.total is not None and abs(y.total - y.change) >= 0.0005


def price_line(y):
    """"Price +7.8%" where the large figure is the return with dividends, else ""."""
    return f"Price {_pct(y.change)}" if _paid(y) else ""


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


W, H, LEFT, RIGHT, BOTTOM = 1140, 790, 8, 48, 40
FONT, TALL, GAP = 11.5, 19, 4
_NARROW, _WIDE = set("iljtfr ,.'"), set("mwMW")


def _width(text):
    """A label's width: Public Sans semibold, by kind of letter, rounded up."""
    return FONT * sum(0.36 if c in _NARROW else 0.92 if c in _WIDE else 0.7 if c.isupper() else 0.6
                      for c in text) + 12


def _hits(a, b, gap=0.0):
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def _crosses(p, q, a, b):
    """Whether segment pq crosses segment ab."""
    def side(o, u, v):
        return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])
    return side(p, q, a) * side(p, q, b) < 0 and side(a, b, p) * side(a, b, q) < 0


def _enters(p, q, box):
    x0, y0, x1, y1 = box
    return _crosses(p, q, (x0, y0), (x1, y1)) or _crosses(p, q, (x0, y1), (x1, y0))


def _labels(y, notes, x, py):
    """[(number, note, tip, box, foot)]: each note's name in a box, near its session, clear of
    the candles and of every other box, with a leader from the candle's tip to the box.

    Every note takes its cheapest free place in turn (short, upright leaders, few crossings).
    Then a few neighbours at a time are lifted and placed again, kept when the whole is
    better. The seed is fixed: the same year gives the same page."""
    at, m = {d: i for i, d in enumerate(y.days)}, moves(y)
    step, floor = x(1) - x(0), H - BOTTOM - 4
    bars = [(x(i) - step / 2, py(y.high[i]) - 5, x(i) + step / 2, py(y.low[i]) + 5) for i in range(len(y.days))]
    options = []
    for k, n in enumerate(notes, 1):
        i, w, found = at[n.date], _width(f"{k} {n.label}"), []
        want = -1 if (n.turn == news.HIGH if n.turn else m[i] > 0) else 1
        for way in (-1, 1):
            tip = (x(i), py(y.high[i]) - 4 if way < 0 else py(y.low[i]) + 4)
            for up in range(16, 440, 6):
                top = tip[1] + way * up - (TALL if way < 0 else 0)
                if not 4 <= top <= floor - TALL:
                    continue
                for shift in range(-150, 151, 10):
                    left = tip[0] - w / 2 + shift
                    box = (left, top, left + w, top + TALL)
                    near = range(max(0, int((min(left, tip[0]) - LEFT) / step) - 1),
                                 min(len(bars), int((max(box[2], tip[0]) - LEFT) / step) + 2))
                    if left < LEFT or box[2] > W - RIGHT or any(_hits(box, bars[j]) for j in near):
                        continue
                    foot = (min(max(tip[0], left + 8), box[2] - 8), box[3] if way < 0 else top)
                    through = sum(_enters(tip, foot, bars[j]) for j in near if j != i
                                  and bars[j][0] < max(tip[0], foot[0]) and bars[j][2] > min(tip[0], foot[0]))
                    found.append((up * 0.6 + abs(foot[0] - tip[0]) * 3 + abs(shift) * 0.1
                                  + (0 if way == want else 90 if n.turn else 35) + through * 25, tip, box, foot))
        options.append(sorted(found))

    def clash(a, b):
        """What two placed notes cost each other."""
        (_, tip, box, foot), (_, tip2, box2, foot2) = a, b
        reach, reach2 = ((min(t[0], q[0]), min(t[1], q[1]), max(t[0], q[2]), max(t[1], q[3]))
                         for t, q in ((tip, box), (tip2, box2)))
        if not _hits(reach, reach2, GAP):
            return 0
        return (1e4 * _hits(box, box2, GAP) + 250 * (_enters(tip, foot, box2) + _enters(tip2, foot2, box))
                + 90 * _crosses(tip, foot, tip2, foot2))

    def best(k, placed):
        pick = None
        for option in options[k]:
            cost = option[0]
            if pick and cost >= pick[0]:
                break
            for other in placed.values():
                cost += clash(option, other)
                if pick and cost >= pick[0]:
                    break
            else:
                pick = (cost, option)
        return pick[1]

    def total(placed):
        got = list(placed.values())
        return sum(p[0] for p in got) + sum(clash(p, q) for i, p in enumerate(got) for q in got[:i])

    placed, rng = {}, random.Random(1)
    for k in sorted(range(len(notes)), key=lambda k: (not notes[k].turn, -k)):
        placed[k] = best(k, placed)
    score = total(placed)
    for _ in range(300):
        k = rng.randrange(len(notes))
        some = list(range(max(0, k - 3), min(len(notes), k + 4)))
        rng.shuffle(some)
        some = some[:rng.randint(2, 5)]
        trial = {j: v for j, v in placed.items() if j not in some}
        for j in some:
            trial[j] = best(j, trial)
        if (got := total(trial)) < score:
            placed, score = trial, got
    return [(k + 1, notes[k], *placed[k][1:]) for k in sorted(placed)]


def chart(y, notes):
    """The year's candles with every note named, and each month's change on the axis."""
    step = (W - LEFT - RIGHT) / len(y.days)
    lo, hi = min(y.low), max(y.high)
    pad = (hi - lo) * 0.27
    lo, hi = lo - pad, hi + pad

    def x(i):
        return LEFT + (i + 0.5) * step

    def py(v):
        return (hi - v) / (hi - lo) * (H - BOTTOM)

    out = [f'<svg class="wchart" viewBox="0 0 {W} {H}" role="group" aria-label="{SYMBOL} daily candles, with '
           f'{len(notes)} named news notes. Each name links to its note below.">']
    tick = next(t for t in (5, 10, 20, 25, 50, 100, 200) if (hi - lo) / t <= 9)
    v = (int(lo / tick) + 1) * tick
    while v < hi:
        if 8 < py(v) < H - BOTTOM - 6:
            out.append(f'<line class="g" x1="{LEFT}" x2="{W - RIGHT}" y1="{py(v):.1f}" y2="{py(v):.1f}"/>'
                       f'<text class="a" x="{W - RIGHT + 8}" y="{py(v) + 4:.1f}">{v:,}</text>')
        v += tick
    change = dict(by_month(y))
    for i, mo in _month_starts(y.days):
        out.append(f'<line class="g" x1="{LEFT + i * step:.1f}" x2="{LEFT + i * step:.1f}" y1="0" y2="{H - BOTTOM}"/>'
                   f'<text class="a" x="{LEFT + i * step + 4:.1f}" y="{H - 21}">{MONTHS[mo - 1]}</text>'
                   f'<text class="a c {_tone(change[mo])}" x="{LEFT + i * step + 4:.1f}" y="{H - 5}">{_pct(change[mo])}</text>')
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
    marks = _labels(y, notes, x, py)
    out += [f'<line class="st" x1="{tip[0]:.1f}" x2="{foot[0]:.1f}" y1="{tip[1]:.1f}" y2="{foot[1]:.1f}"/>'
            for _, _, tip, _, foot in marks]
    for k, n, _, (x0, y0, x1, _), _ in marks:
        cls = "bd" + (" t" if n.turn else "") + (" q" if n.kind == news.STORY else "")
        out.append(f'<a href="#note-{k}" aria-label="Note {k}, {_day(n.date)}: {_esc(n.label)}"><g class="{cls}">'
                   f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{TALL}" rx="4"/>'
                   f'<text x="{(x0 + x1) / 2:.1f}" y="{y0 + 13.5:.1f}"><tspan class="k">{k}</tspan> {_esc(n.label)}</text></g></a>')
    return "".join(out) + "</svg>"


def small(symbol, name, y):
    """One other market: its closes on its own scale, against the close it started from."""
    w, h = 260, 84
    lo, hi = min(*y.close, y.base), max(*y.close, y.base)
    step = w / max(1, len(y.close))

    def py(v):
        return 4 + (hi - v) / ((hi - lo) or 1) * (h - 22)

    line = "M" + "L".join(f"{(i + 0.5) * step:.1f} {py(c):.1f}" for i, c in enumerate(y.close))
    ticks = "".join(f'<text class="a" x="{i * step:.1f}" y="{h - 2}">{MONTHS[mo - 1]}</text>'
                    for i, mo in _month_starts(y.days) if mo in (1, 4, 7, 10))
    return (f'<div class="wsmall"><div class="h"><b>{_esc(name)}</b> <span class="sy">{_esc(symbol)}</span></div>{returns(y)}'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{_esc(name)}, {_esc(symbol)}: price {_pct(y.change)} on the year, '
            f'closes between {min(y.close):,.2f} and {max(y.close):,.2f}">'
            f'<line class="b" x1="0" x2="{w}" y1="{py(y.base):.1f}" y2="{py(y.base):.1f}"/>'
            f'<path class="l" d="{line}"/>{ticks}</svg>'
            f'<div class="r">High {max(y.close):,.2f}, {_day(y.days[y.close.index(max(y.close))])}<br>'
            f'Low {min(y.close):,.2f}, {_day(y.days[y.close.index(min(y.close))])}'
            + (f"<br>{price_line(y)}" if _paid(y) else "") + "</div></div>")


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
.ret span, .ret b { display: block; } .wbig .ret { margin-bottom: 6px; } .wbig .ret span { font-size: 0.9rem; }
.wbig .ret b { font-size: clamp(2.6rem, 8vw, 4.6rem); line-height: 1; font-weight: 700; }
.wbar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; font-size: 0.82rem; }
.wbar a { color: var(--ink-2); }
.wbar button { background: var(--accent); color: var(--ink); border: 1px solid var(--line); border-radius: 4px; padding: 7px 14px; font: inherit; cursor: pointer; }
.wbar button:focus-visible, .wchart a:focus-visible rect { outline: 2px solid var(--ticker); outline-offset: 2px; }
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
svg .a { font-size: 11px; fill: var(--ink-2); }
svg .g { stroke: rgba(255,255,255,0.06); } svg .b { stroke: var(--ink-2); stroke-opacity: 0.55; stroke-dasharray: 3 4; }
svg .cu { fill: var(--wup); } svg .cd { fill: var(--wdn); }
svg .cu.w { stroke: var(--wup); fill: none; } svg .cd.w { stroke: var(--wdn); fill: none; }
svg .st { stroke: var(--ink-2); stroke-opacity: 0.7; } svg .l { fill: none; stroke: var(--ticker); stroke-width: 2; stroke-linejoin: round; }
svg .c.up { fill: var(--wup); } svg .c.dn { fill: var(--wdn); }
.bd rect { fill: var(--surface); stroke: var(--line); } .bd text { font-size: 11.5px; font-weight: 500; fill: var(--ink-2); text-anchor: middle; }
.bd.t rect { stroke: var(--ink-2); } .bd.t text { font-weight: 600; fill: var(--ink); } .bd.q rect { stroke: var(--ink-2); stroke-dasharray: 3 2; }
.bd .k { fill: var(--ticker); font-weight: 600; } .wchart a:hover rect { stroke: var(--ink); }
.wgrid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; }
.wsmall .h { display: flex; gap: 0 6px; align-items: baseline; font-size: 0.85rem; margin-bottom: 6px; }
.wsmall b { color: var(--ink); font-weight: 600; white-space: nowrap; }
.wsmall .ret b.up { color: var(--wup); } .wsmall .ret b.dn { color: var(--wdn); }
.wsmall .ret { margin-bottom: 6px; } .wsmall .ret span { font-size: 0.72rem; } .wsmall .ret b { font-size: 1.35rem; line-height: 1.2; } .wsmall .sy { font-size: 0.72rem; margin-left: auto; } .wsmall svg .a { font-size: 15px; }
.wsmall .r { font-size: 0.72rem; margin-top: 6px; }
.wnotes { list-style: none; margin: 0; padding: 0; columns: 2; column-gap: 36px; font-size: 0.85rem; }
.wnotes li { break-inside: avoid; display: flex; gap: 10px; padding: 8px 6px; border-top: 1px solid var(--line); line-height: 1.4; }
.wnotes li:target { background: var(--wash); outline: 1px solid var(--ticker); }
.wnotes .no { flex: none; width: 22px; height: 22px; border: 1px solid var(--ink-2); border-radius: 50%; text-align: center; line-height: 20px; font-size: 0.72rem; font-weight: 600; color: var(--ink); }
.wnotes b { color: var(--ink); font-weight: 600; } .wnotes em { font-style: normal; } .wnotes p { margin: 2px 0 0; } .wnotes .tag { font-size: 0.72rem; }
.wfoot { margin-top: 24px; font-size: 0.78rem; line-height: 1.5; }
@media (max-width: 900px) { .wt, .wgrid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 700px) { .wnotes { columns: 1; } .wbig { text-align: left; } .wbox svg { min-width: 1140px; } .wsmall svg .a { font-size: 18px; } .wsmall b { white-space: normal; } .wsmall { padding: 10px; } }
@page { size: letter landscape; margin: 0; }
@media print {
  html, body { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  body { padding: 0; } main { max-width: none; } .wbar { display: none; }
  .sheet { break-after: page; padding: 30px 36px 24px; box-decoration-break: clone; -webkit-box-decoration-break: clone; } .sheet:last-child { break-after: auto; }
  h1.w { font-size: 3rem; } .wtop { flex-wrap: nowrap; } .wbig .ret b { font-size: 3.4rem; }
  .wsec { margin-top: 16px; } .wtop { margin-bottom: 12px; } .wtile, .wsmall { padding: 7px 14px; }
  .wt { grid-template-columns: repeat(4, 1fr); } .wgrid { grid-template-columns: repeat(5, 1fr); } .wsec:first-child { margin-top: 0; }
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
<div class="wbig">{returns(qqq)}{SYMBOL}{" price " + _pct(qqq.change) if _paid(qqq) else ""}, {qqq.base:,.2f} to {qqq.close[-1]:,.2f}</div></div>
{tiles(qqq)}
<section class="wsec"><h2>The rest of the market</h2>
<p>Large figures are returns with dividends reinvested. Lines are daily closing prices, each on its own scale, and the dashed line is the last close of {year - 1}.</p>
<div class="wgrid">{"".join(small(*h) for h in held)}</div></section>
</div>
<div class="sheet">
<section class="wsec"><h2>The year and its news</h2>
<p>{SYMBOL}'s daily candles and the year's {len(notes)} stories, numbered to the list that follows. Bright labels are highs and lows that
{SYMBOL} moved {news.SWING:.0%} or more away from. A dashed box had no headline. Under each month is its change. The dashed line is the last close of {year - 1}.</p>
<div class="wbox">{chart(qqq, notes)}</div></section>
</div>
<div class="sheet">
<section class="wsec"><h2>The {len(notes)} stories</h2>
<p>{SYMBOL}'s move that day beside each. A note says what was in the air, not what caused the move.</p>
{note_list(qqq, notes)}</section>
<div class="wfoot">Prices through {span}. {asof}Prices, levels and daily moves leave dividends out; "with dividends" reinvests them, before any
tax. Every market is shown
through an exchange-traded fund, which can differ from the market itself, oil most of all. The dollar fund also earns interest, so it has
risen more than the dollar index.
Context, not signal. internals.bluemagicai.com</div>
</div>
</main>
</body>
</html>
"""
