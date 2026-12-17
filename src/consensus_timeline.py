"""The year's consensus stories on one page: which narratives stuck, and for how long.

The weekly snapshot (`consensus_page`) says what the crowd thinks this week. This module
reads every week of a year and keeps only the stories that **persisted**, so the year can
be read at a glance: a lane per theme, a bar per story, shaded by how much of the crowd
was telling it each week.

**The data** is the optional `stories` list in each weekly file
(docs/consensus-publishing.md): `{id, title, emoji?, theme, mood, voices, of, line?}`.
`id` is the stable slug that ties one week's story to the next; nothing else is matched.

**The persistence rule** (the three constants below):

- A story is *present* in a week when that week's file lists it.
- A *run* is a stretch of weeks in which the story is never absent for more than
  `MAX_GAP` weeks in a row; a quiet week inside a run is bridged, not a break.
- A run makes the timeline when it holds `MIN_WEEKS` present weeks inside some
  `WINDOW` consecutive weeks. One-week and two-week stories never do.
- A run that reaches the newest week without qualifying yet is *on watch*: drawn as a
  dashed stub, because it may still become a story.

Everything here is computed from the files; nothing is stored between runs, so changing
a constant redraws the whole year.
"""
from __future__ import annotations

import html
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

#: A run needs this many present weeks ...
MIN_WEEKS = 3
#: ... inside this many consecutive weeks.
WINDOW = 4
#: A run survives this many absent weeks in a row.
MAX_GAP = 1

#: Lanes, top to bottom. A theme not listed here is drawn last.
THEME_ORDER = ("Fed and rates", "Inflation", "Growth and earnings", "AI and tech",
               "Dollar and FX", "Commodities", "Crypto", "Politics and policy")

#: The crowd's mood inside the story: is it a reason to buy, a reason to sell, or argued
#: both ways. Colours match the snapshot's green and red; amber is the contested middle.
MOODS = {"greed": ("#5fb37a", "Optimistic"), "fear": ("#e0705f", "Fearful"),
         "mixed": ("#d9a441", "Contested")}


@dataclass
class Run:
    start: int                      # index into the year's weeks
    end: int
    cells: dict = field(default_factory=dict)   # week index -> share of voices (0..1)
    qualified: bool = False

    @property
    def present(self):
        return len(self.cells)

    @property
    def peak(self):
        return max(self.cells, key=self.cells.get)


@dataclass
class Story:
    id: str
    title: str
    emoji: str
    theme: str
    mood: str
    line: str
    runs: list


def _e(text):
    return html.escape(str(text), quote=True)


def _qualifies(present):
    """`MIN_WEEKS` of the sorted week indices fall inside one `WINDOW`."""
    return any(present[i + MIN_WEEKS - 1] - present[i] < WINDOW
               for i in range(len(present) - MIN_WEEKS + 1))


def build(docs):
    """The year's stories from its weekly docs (oldest first).

    Returns (weeks, kept, watching, dropped): the week dates, the stories with a
    qualifying run, the unqualified stories still alive in the newest week, and the rest.
    """
    weeks = [d["week"] for d in docs]
    seen, meta = defaultdict(dict), {}
    for i, doc in enumerate(docs):
        for s in doc.get("stories", []):
            seen[s["id"]][i] = s["voices"] / s["of"] if s.get("of") else 0.0
            meta[s["id"]] = s        # the newest week's wording wins
    kept, watching, dropped = [], [], []
    last = len(weeks) - 1
    for sid, cells in seen.items():
        idx, runs, cur = sorted(cells), [], []
        for i in idx:
            if cur and i - cur[-1] - 1 > MAX_GAP:
                runs.append(cur)
                cur = []
            cur.append(i)
        runs.append(cur)
        runs = [Run(r[0], r[-1], {i: cells[i] for i in r}, _qualifies(r)) for r in runs]
        m = meta[sid]
        story = Story(sid, m["title"], m.get("emoji", ""), m.get("theme", "Other"),
                      m.get("mood", "mixed"), m.get("line", ""), runs)
        good = [r for r in runs if r.qualified]
        tail = runs[-1]
        if good:
            story.runs = good
            kept.append(story)
        elif tail.present >= 2 and last - tail.end <= MAX_GAP:
            story.runs = [tail]
            watching.append(story)
        else:
            dropped.append(story)
    return weeks, kept, watching, dropped


# --- drawing -----------------------------------------------------------------------------

W, LEFT, RIGHT = 1120, 132, 14
ROW, BAR = 30, 20
CHAR = 6.6          # rough width of one 12px label character


def _d(week):
    return date.fromisoformat(week)


def _fmt(week):
    d = _d(week)
    return f"{d.strftime('%b')} {d.day}"


def _label(s):
    return f"{s.emoji} {s.title}".strip()


def _place(s, cw, dashed):
    """Where the story's label goes: inside its last bar when it fits, else to the right,
    else (no room before the edge) to the left. Returns (mode, x0, x1) of bar plus label."""
    r = s.runs[-1]
    x0, x1 = LEFT + r.start * cw, LEFT + (r.end + 1) * cw
    need = (len(_label(s)) + (11 if dashed else 0)) * CHAR + 14
    if not dashed and x1 - x0 >= need:
        return "in", x0, x1
    if not dashed and x1 + need <= W:
        return "right", x0, x1 + need
    return "left", x0 - need, x1


def _pack(stories, cw, watch_ids):
    """Stories of one theme into as few rows as fit, leaving room for each label."""
    rows = []
    for s in sorted(stories, key=lambda s: s.runs[0].start):
        _mode, a0, a1 = _place(s, cw, s.id in watch_ids)
        spans = [(LEFT + r.start * cw, LEFT + (r.end + 1) * cw) for r in s.runs[:-1]]
        spans.append((a0, a1))
        for row in rows:
            if all(b <= x0 - 8 or a >= x1 + 8 for x0, x1 in spans for a, b in row["spans"]):
                break
        else:
            row = {"spans": [], "stories": []}
            rows.append(row)
        row["spans"] += spans
        row["stories"].append(s)
    return rows


def _bar(s, weeks, cw, x_of, y, top_share, dashed=False):
    colour = MOODS.get(s.mood, MOODS["mixed"])[0]
    out = []
    for n, r in enumerate(s.runs):
        x0, w = x_of(r.start), (r.end - r.start + 1) * cw
        tip = (f"{s.title}: {_fmt(weeks[r.start])} to {_fmt(weeks[r.end])}, "
               f"{r.present} weeks, peak {round(100 * r.cells[r.peak])}% of voices "
               f"({_fmt(weeks[r.peak])})")
        out.append(f'<g><title>{_e(tip)}</title>')
        if dashed:
            out.append(f'<rect x="{x0:.1f}" y="{y}" width="{w - 2:.1f}" height="{BAR}" rx="4" '
                       f'fill="{colour}" fill-opacity=".12" stroke="{colour}" '
                       f'stroke-dasharray="3 3"/>')
        else:
            clip = f"c-{s.id}-{n}"
            out.append(f'<clipPath id="{clip}"><rect x="{x0:.1f}" y="{y}" width="{w - 2:.1f}" '
                       f'height="{BAR}" rx="4"/></clipPath><g clip-path="url(#{clip})">')
            for i in range(r.start, r.end + 1):
                share = r.cells.get(i)
                op = 0.10 if share is None else 0.28 + 0.72 * min(1, share / top_share)
                out.append(f'<rect x="{x_of(i):.1f}" y="{y}" width="{cw + .5:.1f}" '
                           f'height="{BAR}" fill="{colour}" fill-opacity="{op:.2f}"/>')
            out.append("</g>")
            px = x_of(r.peak) + cw / 2 - 1
            out.append(f'<path d="M{px - 4:.1f} {y - 6} h8 l-4 5z" fill="{colour}"/>')
        out.append("</g>")
        if n == len(s.runs) - 1:
            mode = _place(s, cw, dashed)[0]
            text = _label(s) + (" · on watch" if dashed else "")
            if mode == "in":
                out.append(f'<text x="{x0 + 7:.1f}" y="{y + 14}" class="lab in">{_e(text)}</text>')
            elif mode == "right":
                out.append(f'<text x="{x0 + w + 4:.1f}" y="{y + 14}" class="lab out">'
                           f'{_e(text)}</text>')
            else:
                out.append(f'<text x="{x0 - 6:.1f}" y="{y + 14}" text-anchor="end" '
                           f'class="lab out">{_e(text)}</text>')
    return "".join(out)


def _wrap(text, width=12):
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    return lines[:2]


def chart(weeks, kept, watching, dropped):
    """The timeline as one inline SVG."""
    n = len(weeks)
    cw = (W - LEFT - RIGHT) / n

    def x_of(i):
        return LEFT + i * cw

    top_share = max((v for s in kept for r in s.runs for v in r.cells.values()), default=1)
    months = []                                   # (label, first index, last index)
    for i, wk in enumerate(weeks):
        m = _d(wk).strftime("%b")
        if months and months[-1][0] == m:
            months[-1][2] = i
        else:
            months.append([m, i, i])

    out, y = [], 18
    for m, a, _b in months:
        out.append(f'<text x="{x_of(a) + 3:.1f}" y="{y}" class="mon">{m}</text>')
    head = y + 8

    # The lead story of each month: the kept story with the most voice-weeks in it.
    y = head + 6
    out.append(f'<text x="0" y="{y + 16}" class="theme">Lead story</text>')
    for m, a, b in months:
        tot = defaultdict(float)
        for s in kept:
            for r in s.runs:
                for i, v in r.cells.items():
                    if a <= i <= b:
                        tot[s.id] += v
        if not tot:
            continue
        s = next(s for s in kept if s.id == max(tot, key=tot.get))
        colour = MOODS.get(s.mood, MOODS["mixed"])[0]
        x0, w = x_of(a), (b - a + 1) * cw
        out.append(f'<g><title>{_e(m)}: {_e(s.title)}</title><rect x="{x0 + 1:.1f}" y="{y}" '
                   f'width="{w - 3:.1f}" height="46" rx="4" fill="{colour}" fill-opacity=".16" '
                   f'stroke="{colour}" stroke-opacity=".5"/>')
        lines = _wrap(s.title, max(8, int(w / 6.2)))
        out.append(f'<text x="{x0 + w / 2:.1f}" y="{y + 15}" text-anchor="middle" '
                   f'class="lead e">{_e(s.emoji)}</text>')
        for k, ln in enumerate(lines):
            out.append(f'<text x="{x0 + w / 2:.1f}" y="{y + 28 + 11 * k}" text-anchor="middle" '
                       f'class="lead">{_e(ln)}</text>')
        out.append("</g>")
    y += 46 + 16
    lanes_top = y

    themes = defaultdict(list)
    for s in kept + watching:
        themes[s.theme].append(s)
    order = [t for t in THEME_ORDER if t in themes] + sorted(set(themes) - set(THEME_ORDER))
    watch_ids = {s.id for s in watching}
    body = []
    for t in order:
        rows = _pack(themes[t], cw, watch_ids)
        body.append(f'<line x1="0" x2="{W}" y1="{y - 5}" y2="{y - 5}" class="rule"/>')
        body.append(f'<text x="0" y="{y + 18}" class="theme">{_e(t)}</text>')
        for row in rows:
            for s in row["stories"]:
                body.append(_bar(s, weeks, cw, x_of, y + 4, top_share, s.id in watch_ids))
            y += ROW
        y += 4
    body.append(f'<line x1="0" x2="{W}" y1="{y - 5}" y2="{y - 5}" class="rule"/>')

    # What the rule left out: one dot per dropped story, in the week it flashed.
    flashes = defaultdict(int)
    for s in dropped:
        for r in s.runs:
            for i in r.cells:
                flashes[i] += 1
    body.append(f'<text x="0" y="{y + 14}" class="theme dim">Did not stick</text>')
    tall = max(flashes.values(), default=0)
    for i, c in flashes.items():
        for k in range(c):
            body.append(f'<circle cx="{x_of(i) + cw / 2:.1f}" cy="{y + 6 + 8 * k}" r="2.6" '
                        f'class="flash"/>')
    y += max(22, 8 * tall + 8)
    height = y + 4

    grid = "".join(f'<line x1="{x_of(a):.1f}" x2="{x_of(a):.1f}" y1="{head}" y2="{height}" '
                   f'class="grid"/>' for _m, a, _b in months)
    now_x = x_of(n - 1) + cw / 2
    now = (f'<line x1="{now_x:.1f}" x2="{now_x:.1f}" y1="{lanes_top - 8}" y2="{height}" '
           f'class="now"/>')
    return (f'<svg viewBox="0 0 {W} {height}" role="img" class="tl" '
            f'aria-label="Timeline of the year\'s persisting consensus stories">'
            f'{grid}{"".join(out)}{"".join(body)}{now}</svg>')


def table(weeks, kept):
    rows = []
    for s in sorted(kept, key=lambda s: s.runs[0].start):
        colour, mood = MOODS.get(s.mood, MOODS["mixed"])
        ran = "; ".join(f"{_fmt(weeks[r.start])} to {_fmt(weeks[r.end])}" for r in s.runs)
        n = sum(r.present for r in s.runs)
        best = max(s.runs, key=lambda r: r.cells[r.peak])
        rows.append(
            f'<tr><td class="k">{_e(_label(s))}</td><td>{_e(s.theme)}</td>'
            f'<td style="color:{colour}">{mood}</td><td>{_e(ran)}</td><td class="num">{n}</td>'
            f'<td class="num">{round(100 * best.cells[best.peak])}% · {_fmt(weeks[best.peak])}</td>'
            f'<td>{_e(s.line)}</td></tr>')
    head = "".join(f"<th>{h}</th>" for h in
                   ("Story", "Theme", "Crowd mood", "Ran", "Weeks", "Peak share", "In a line"))
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def legend():
    moods = " ".join(f'<i style="background:{c}"></i>{label.lower()}'
                     for c, label in MOODS.values())
    return (f'<p class="legend tlg">{moods} · a darker week is a week when more of the voices '
            f'told the story · &#9662; marks its peak · a faint week inside a bar is a quiet '
            f'week the story came back from · dashed is on watch: here two weeks running, '
            f'not yet a story · each grey dot is a story that came and went.</p>')


CSS = """
.tl { width: 100%; min-width: 880px; height: auto; display: block; font-family: var(--sans); }
.tlw { overflow-x: auto; }
.tl .mon { fill: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .05em; }
.tl .theme { fill: var(--ink-2); font-size: 12px; font-weight: 600; }
.tl .theme.dim { fill: var(--muted); font-weight: 400; }
.tl .grid { stroke: var(--line); stroke-width: 1; }
.tl .rule { stroke: var(--line); stroke-width: 1; }
.tl .now { stroke: var(--ticker); stroke-width: 1.5; stroke-dasharray: 2 3; }
.tl .lab { font-size: 12px; fill: var(--ink); }
.tl .lab.in { font-weight: 600; paint-order: stroke; stroke: rgba(13,16,19,.55); stroke-width: 2.5px; }
.tl .lab.out { fill: var(--ink-2); }
.tl .lead { font-size: 10px; fill: var(--ink); }
.tl .lead.e { font-size: 13px; }
.tl .flash { fill: var(--muted); opacity: .55; }
.tlg i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin: 0 4px 0 8px; }
.tlg i:first-child { margin-left: 0; }
td.num { white-space: nowrap; font-variant-numeric: tabular-nums; }
.sample { border: 1px dashed #d9a441; color: #d9a441; border-radius: 6px; padding: 8px 12px;
  font-size: 0.85rem; margin: 0 0 12px; }
"""


def week_dates(year):
    """Every Sunday of `year`: the dates the weekly files are named for."""
    d = date(year, 1, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    out = []
    while d.year == year:
        out.append(d.isoformat())
        d += timedelta(days=7)
    return out
