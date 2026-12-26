"""The year-ahead outlook page: what the professionals expect for next year, kept running.

`outlook-YYYY.html` on consensus.bluemagicai.com, beside the weekly snapshot. The snapshot
asks what the crowd thinks this week; this page asks where banks, strategists, surveys and
official forecasters see the year ending, and who has changed their mind. No retail and no
YouTube (Matt, Dec 21 2026), except the two he asked for: the RiskReversal desk (Dec 24)
and Lyn Alden (Dec 26). docs/consensus-publishing.md has the file's schema.

**The data is one JSON file per year, `consensus/outlook/YYYY.json`, and it is a ledger.**
A forecaster who changes a number gets a new row in `calls`; the old row stays. So "what
moved" is computed here from two dated rows and never written by hand. A row can carry
`was` when the earlier number is known only from the report of the change.

What counts toward the median: one team, one vote (UBS and its wealth arm forecast
separately, so both count), on its newest forecast for the end of the year, or twelve
months out, or the year's last quarter or half. Polls, surveys and official projections
are drawn beside the houses and not counted, because they are already averages of the same
people. Full-year averages are shown and not counted. A forecast nobody has published or
confirmed in STALE_DAYS is shown hollow and not counted.
"""
from __future__ import annotations

import calendar
import html
import json
import re
from datetime import date, timedelta
from statistics import median, quantiles

SCHEMA = 1
FILE_RE = re.compile(r"^\d{4}$")
#: Days after its date (or its last confirmation) that a forecast stops counting.
STALE_DAYS = 75
#: How far back "What moved" looks from the file's `updated` date, and what is "new".
MOVED_DAYS, NEW_DAYS = 45, 7
#: Fewer counted houses than this and the median is marked thin.
THIN = 3
#: Counted houses needed before the summary chart marks the middle half of them.
MIDDLE = 5
#: Dots closer than this, in percent of the strip, would hide each other, so they are stacked.
TOUCH = 1.75
#: Horizons that count toward the year-end median. "full-year" is earnings per share,
#: which has no year-end level.
COUNTED = ("year-end", "12-month", "Q4 average", "H2 average", "full-year")
BASES = COUNTED + ("full-year average",)
KINDS = ("house", "poll", "survey", "official", "newsletter")
STATUS = {"yes": "Yes", "watch": "Watch", "no": "Not yet"}


def _e(text):
    return html.escape(str(text), quote=True)


def years(data_dir):
    """The years with an outlook file, newest first."""
    d = data_dir / "outlook"
    if not d.is_dir():
        return []
    return sorted((int(p.stem) for p in d.glob("*.json") if FILE_RE.match(p.stem)),
                  reverse=True)


def load(data_dir, year):
    with open(data_dir / "outlook" / f"{year}.json", encoding="utf-8") as f:
        return json.load(f)


def page_name(year):
    return f"outlook-{year}.html"


def _num(metric, value):
    """A number in the metric's own format, halves rounded up (4.125 is 4.13, 3.625 is
    3.63), where str.format alone rounds one down and the next up."""
    return metric["fmt"].format(value + 1e-9)


# --- what the page computes from the ledger ----------------------------------------

def day(text):
    """A row's date. "2026-11" (only the month is known) is the month's last day."""
    if re.fullmatch(r"\d{4}-\d{2}", str(text)):
        y, m = map(int, text.split("-"))
        return date(y, m, calendar.monthrange(y, m)[1])
    return date.fromisoformat(text)


def kind(doc, source):
    return doc.get("kinds", {}).get(source, "house")


def _newest(rows, key):
    """{key: [rows, oldest first]}, in file order within a day."""
    out = {}
    for r in sorted(rows, key=lambda r: day(r["date"])):
        out.setdefault(key(r), []).append(r)
    return out


def current(doc, metric):
    """Each source's newest call on one metric: the row plus `kind`, `stale`, `counted`
    and `prev` (its previous number, or None). Highest number first."""
    today = day(doc["updated"])
    out = []
    rows = [c for c in doc["calls"] if c["metric"] == metric["id"]]
    for source, hist in _newest(rows, lambda c: c["source"]).items():
        c = dict(hist[-1])
        seen = max(day(c["date"]), day(c.get("confirmed") or c["date"]))
        c["kind"] = kind(doc, source)
        c["stale"] = (today - seen).days > STALE_DAYS
        c["counted"] = (c["kind"] == "house" and not c["stale"]
                        and c.get("basis", "year-end") in COUNTED)
        c["prev"] = hist[-2]["value"] if len(hist) > 1 else c.get("was")
        out.append(c)
    return sorted(out, key=lambda c: (-c["value"], c["source"]))


def side(metric, value):
    """'up', 'down' or 'flat' against today's level; None when the metric has no level."""
    if metric.get("now") is None:
        return None
    gap = value - metric["now"]
    return "flat" if abs(gap) <= metric["flat"] else "up" if gap > 0 else "down"


def consensus(doc, metric):
    """The median of the counted houses, their range, and how they split against today."""
    vals = [c["value"] for c in current(doc, metric) if c["counted"]]
    if not vals:
        return None
    sides = [side(metric, v) for v in vals]
    quarter = quantiles(vals, n=4, method="inclusive") if len(vals) >= MIDDLE else None
    return {"n": len(vals), "median": median(vals), "low": min(vals), "high": max(vals),
            "middle": (quarter[0], quarter[2]) if quarter else None,
            "thin": len(vals) < THIN, **{s: sides.count(s) for s in ("up", "down", "flat")}}


def moves(doc):
    """Changed calls in the last MOVED_DAYS, newest first: numbers that moved by the
    metric's `shift` or more, and written views whose `lean` changed."""
    today = day(doc["updated"])
    metrics = {m["id"]: m for m in doc["metrics"]}
    out = []

    def recent(r):
        return today - timedelta(days=MOVED_DAYS) <= day(r["date"]) <= today

    for (mid, source), hist in _newest(
            doc["calls"], lambda c: (c["metric"], c["source"])).items():
        m = metrics[mid]
        olds = [hist[0].get("was")] + [h["value"] for h in hist[:-1]]
        for old, new in zip(olds, hist):
            # The rounding keeps 1.16 to 1.14 a move of exactly 0.02.
            if old is None or not recent(new) or \
                    round(abs(new["value"] - old), 6) < m["shift"]:
                continue
            out.append({"date": new["date"], "what": m["name"], "source": source,
                        "was": _num(m, old), "now": _num(m, new["value"]),
                        "way": m["up"] if new["value"] > old else m["down"],
                        "metric": mid, "url": new.get("url")})
    for (topic, source), hist in _newest(
            doc.get("reads", []), lambda r: (r["topic"], r["source"])).items():
        for old, new in zip(hist, hist[1:]):
            if recent(new) and old["lean"] != new["lean"]:
                out.append({"date": new["date"], "what": topic, "source": source,
                            "was": old["lean"], "now": new["lean"], "way": "",
                            "metric": None, "url": new.get("url")})
    out.sort(key=lambda m: day(m["date"]), reverse=True)
    for m in out:
        m["new"] = (today - day(m["date"])).days < NEW_DAYS
    return out


# --- rendering ---------------------------------------------------------------------

def _when(row):
    if re.fullmatch(r"\d{4}-\d{2}", row["date"]):
        return f"{day(row['date']):%b %Y}"
    d = day(row["date"])
    return f"{'as of ' if row.get('listed') else ''}{d:%b} {d.day}"


def _link(text, url):
    return f'<a href="{_e(url)}" rel="noopener">{_e(text)}</a>' if url else _e(text)


def _value(m, c):
    if c.get("low") is not None:
        return f'{_num(m, c["low"])}–{_num(m, c["high"])}'
    return _num(m, c["value"])


def _tbl(cols, rows, cls=""):
    """Rows of ready HTML cells; data-l is the label each cell wears on a phone."""
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(
        f'<td{" class=k" if i == 0 else ""} data-l="{_e(cols[i])}">{c}</td>'
        for i, c in enumerate(r)) + "</tr>" for r in rows)
    return (f'<div class="tw {cls}"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _card(title, body, sub="", sid="", cls=""):
    sub = f'<p class="lede">{_e(sub)}</p>' if sub else ""
    sid = f' id="{sid}"' if sid else ""
    return f'<section class="card{cls}"{sid}><h2>{_e(title)}</h2>{sub}{body}</section>'


def _split(m, c):
    """'11 of 14 weaker', or the full split when no side has a majority."""
    if m.get("now") is None:
        return '<span class="nt">No level today to compare</span>'
    words = {"up": m["up"].lower(), "down": m["down"].lower(), "flat": "about flat"}
    top = max(words, key=lambda s: c[s])
    if c[top] * 2 > c["n"]:
        return f'{c[top]} of {c["n"]} {words[top]}'
    return "Split: " + ", ".join(f"{c[s]} {w}" for s, w in words.items() if c[s])


def _range(m, c):
    """One asset's range on its own scale: a line from the lowest counted call to the highest,
    a thick bar over the middle half, the median, and today's level."""
    now = m.get("now")
    ends = [c["low"], c["high"]] + ([now] if now is not None else [])
    lo, width = min(ends), (max(ends) - min(ends)) or 1

    def x(v):
        return 1 + 98 * (v - lo) / width

    def bar(cls, a, b):
        return f'<i class="{cls}" style="left:{x(a):.1f}%;width:{x(b) - x(a):.1f}%"></i>'

    text = f'{_num(m, c["low"])}–{_num(m, c["high"])}'
    marks = bar("all", c["low"], c["high"])
    if c["middle"]:
        marks += bar("half", *c["middle"])
    if now is not None:
        marks += f'<s class="now" style="left:{x(now):.1f}%"></s>'
    marks += f'<s class="med" style="left:{x(c["median"]):.1f}%"></s>'
    return f'<span class="rb" aria-hidden="true">{marks}</span><small>{text}</small>'


def _glance(doc, moved):
    rows = []
    for m in doc["metrics"]:
        c = consensus(doc, m)
        name = f'<a href="#{m["id"]}">{_e(m["name"])}</a>'
        if m["id"] == "eurusd":
            name += "<small>shown as the euro in dollars</small>"
        now = _num(m, m["now"]) if m.get("now") is not None else "–"
        if not c:
            rows.append([name, now, "No current forecast", "–", "–", "–"])
            continue
        mid = f'<b>{_num(m, c["median"])}</b>' + (
            f'<small>thin: {c["n"]} houses</small>' if c["thin"] else "")
        ways = [x["way"] for x in moved if x["metric"] == m["id"]]
        shifted = ", ".join(f"{ways.count(w)} {w.lower()}" for w in (m["up"], m["down"])
                            if w in ways) or '<span class="nt">None</span>'
        rows.append([name, now, _range(m, c), mid, _split(m, c), shifted])
    key = ('<p class="note key"><span><s class="now"></s>today</span>'
           '<span><s class="med"></s>median</span>'
           '<span><i class="half"></i>middle half of the forecasts</span>'
           '<span><i class="all"></i>lowest to highest</span></p>')
    return _tbl(["", "Now", f"Forecasts for the end of {doc['year']}", "Median", "Against today",
                 f"Calls moved, {MOVED_DAYS} days"], rows, "duo glance") + key


def _strip(m, calls):
    """Every current call on one line: filled dots are the houses the median counts, hollow
    dots the ones it does not, diamonds the polls, surveys and official forecasts."""
    vals = [c["value"] for c in calls] + ([m["now"]] if m.get("now") is not None else [])
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.06 or 1
    lo, hi = lo - pad, hi + pad

    def x(v):
        return 100 * (v - lo) / (hi - lo)

    marks, rows = [], []          # rows: where the marks on each level sit
    for c in calls:
        at, level = x(c["value"]), 0
        while level < len(rows) and any(abs(at - o) < TOUCH for o in rows[level]):
            level += 1
        rows[level:level + 1] = [rows[level] + [at] if level < len(rows) else [at]]
        cls = "ref" if c["kind"] != "house" else "" if c["counted"] else "off"
        tip = f'{c["source"]}: {_value(m, c)} ({c.get("basis", "year-end")}, {_when(c)})'
        marks.append(f'<i class="{cls}" style="left:{at:.1f}%;'
                     f'bottom:{4 + 11 * level}px" title="{_e(tip)}"></i>')
    tall = 11 * len(rows) + 8
    counted = [c["value"] for c in calls if c["counted"]]
    lines = ""

    def f(v):
        return _num(m, v)

    if m.get("now") is not None:
        lines += f'<s class="now" style="left:{x(m["now"]):.1f}%"></s>'
    if counted:
        lines += f'<s class="med" style="left:{x(median(counted)):.1f}%"></s>'
    key = ([f'<span><s class="now"></s>today {f(m["now"])}</span>']
           if m.get("now") is not None else [])
    if counted:
        key.append(f'<span><s class="med"></s>median {f(median(counted))}</span>')
    ends = (f'<div class="ends"><span>{f(min(vals))}</span><span>{" ".join(key)}</span>'
            f'<span>{f(max(vals))}</span></div>')
    return f'<div class="strip" style="height:{tall}px">{lines}{"".join(marks)}</div>{ends}'


def _calls_table(m, calls):
    rows = []
    for c in calls:
        why = [] if c["counted"] else [
            "older" if c["stale"] else c["kind"] if c["kind"] != "house" else "not counted"]
        tag = f' <em class="hl">{why[0]}</em>' if why else ""
        was = _num(m, c["prev"]) if c["prev"] is not None else ""
        rows.append([_link(c["source"], c.get("url")) + tag, _value(m, c),
                     _e(c.get("basis", "year-end")), _e(_when(c)), was, _e(c.get("note", ""))])
    return _tbl(["Source", "Call", "Horizon", "Published", "Was", "Note"], rows, "duo")


def _cot_line(c):
    """Speculators' net position in dollar index futures, and how unusual it is."""
    d, side = day(c["date"]), "long" if c["net"] >= 0 else "short"
    return (f'<br>Speculators net {side} {abs(c["net"]):,} dollar index contracts, higher than '
            f'{c["pct"]}% of the past three years (COT, {d:%b} {d.day})')


def _signals(sig):
    rows = [[_e(r["sign"]), _e(r["now"]) + (_cot_line(r["cot"]) if r.get("cot") else ""),
             f'<span class="st {r["status"]}">{STATUS[r["status"]]}</span>']
            for r in sig["rows"]]
    return (f'<h3>{_e(sig["title"])}</h3><p class="lede">{_e(sig["intro"])}</p>'
            + _tbl(["Sign", "Where it stands", "Seen?"], rows))


def _metric_card(doc, m):
    calls = current(doc, m)
    if not calls:
        return ""
    body = _strip(m, calls)
    if m["id"] == "eurusd" and doc.get("signals"):
        body += _signals(doc["signals"])
    body += (f'<details class="fold"><summary>All {len(calls)} calls</summary>'
             f'{_calls_table(m, calls)}</details>')
    wide = m["id"] == "eurusd" and bool(doc.get("signals"))      # its table needs the width
    return _card(m["name"], body, sub=m["axis"], sid=m["id"], cls=" wide" if wide else "")


def _moved_card(moved):
    if not moved:
        body = f'<p class="lede">No call has moved in the last {MOVED_DAYS} days.</p>'
    else:
        body = _tbl(["Who", "On", "Was", "Now", "Published"], [[
            _link(x["source"], x["url"]) + (' <em class="hl">new</em>' if x["new"] else ""),
            _e(x["what"]), _e(x["was"]),
            f'<b>{_e(x["now"])}</b>' + (f' <span class="nt">{_e(x["way"].lower())}</span>'
                                        if x["way"] else ""),
            _e(_when(x))] for x in moved], "duo")
    return _card("What moved", body, sid="moved",
                 sub=f"Forecasts changed in the last {MOVED_DAYS} days, newest first.")


def _reads_card(doc):
    groups = _newest(doc.get("reads", []), lambda r: (r["topic"], r["source"]))
    if not groups:
        return ""
    topics = list(dict.fromkeys(r["topic"] for r in doc["reads"]))
    rows, last = [], None
    for topic in topics:
        for (t, source), hist in groups.items():
            if t != topic:
                continue
            r = hist[-1]
            rows.append([_e(topic) if topic != last else "", _link(source, r.get("url")),
                         _e(r["lean"]), _e(r["view"]), _e(_when(r))])
            last = topic
    return _card("What they say", _tbl(["Topic", "Source", "Lean", "View", "Published"], rows),
                 sub="Surveys and views that are not a year-end number.", sid="views")


def _outliers_card(doc):
    items = []
    for o in doc.get("outliers", []):
        links = " · ".join(_link(x["label"], x["url"]) for x in o.get("links", []))
        items.append(f'<p><b>{_e(o["source"])}</b> <span class="nt">({_e(_when(o))})</span>: '
                     f'{_e(o["view"])} <span class="note">{links}</span></p>')
    if not items:
        return ""
    return _card("Outside the consensus", "".join(items), sid="outliers",
                 sub="Watched for contrast and not counted anywhere above.")


def _levels_note(doc):
    """When the "Now" column was read, which can be days before the page's own date."""
    days = {day(m["now_date"]) for m in doc["metrics"] if m.get("now_date")}
    if not days:
        return ""
    d = min(days)
    return f'<p class="note">Levels in “Now” are the {d:%b} {d.day} close.</p>'


HOW = (f"<li>In the chart above, each row has its own scale. The middle half is marked only "
       f"when at least {MIDDLE} teams count. The dollar is the euro in dollars, so further right "
       f"means a weaker dollar.</li>"
       f"<li>One team, one vote: the median counts each forecasting team's newest call for the "
       f"end of the year, or twelve months out, or the last quarter or half.</li>"
       f"<li>Polls, surveys and official forecasts are diamonds and are not counted, because "
       f"they already average many forecasters.</li>"
       f"<li>Hollow dots are not counted either: full-year averages, and forecasts not "
       f"published or confirmed in {STALE_DAYS} days.</li>"
       f"<li>“As of” is the day a forecast was listed, when its own date is not given.</li>")


def render(doc, nav, base_css):
    """The year's outlook as a full HTML document."""
    year, moved = doc["year"], moves(doc)
    d = day(doc["updated"])
    jump = "".join(f'<a href="#{m["id"]}">{_e(m["name"])}</a>' for m in doc["metrics"])
    parts = [
        nav,
        '<header class="top"><div><div class="eyebrow">Banks · strategists · surveys · '
        'official forecasts · no retail</div>'
        f'<h1><span class="tk">{year} outlook</span> where the professionals see it ending'
        f'</h1></div><div class="asof">Updated <b>{d:%b} {d.day}, {d:%Y}</b><br>'
        '<a class="mail" href="./">&larr; This week\'s snapshot</a></div></header>',
        f'<nav class="jump" aria-label="Sections"><span>Jump to</span><a href="#moved">'
        f'What moved</a>{jump}</nav>',
        f'<section class="card bottom"><h2>Bottom line</h2><p>{_e(doc["summary"])}</p>'
        '</section>',
        _card("At a glance", _glance(doc, moved) + _levels_note(doc)
              + f'<details class="fold how"><summary>How to read this</summary><ul>{HOW}</ul>'
                '</details>'),
        _moved_card(moved)]
    parts += ['<div class="pairs">', *(_metric_card(doc, m) for m in doc["metrics"]), '</div>']
    parts += [_reads_card(doc), _outliers_card(doc),
              '<footer><p>Forecasts are collected by Claude from public write-ups, and each '
              'name links to where its number was read. This page describes what others '
              'expect; it is not advice.</p></footer>']
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{year} outlook: what the professionals expect</title>'
            f'<meta name="description" content="{_e(doc["summary"][:155])}">'
            f'<style>{base_css}{CSS}</style></head><body><main>{"".join(parts)}</main>'
            '</body></html>')


CSS = """
td small { display: block; font-size: 0.68rem; font-weight: 400; color: var(--muted); }
td b { color: var(--ink); }
.card h3 { color: var(--ink); font-size: 0.92rem; margin: 16px 0 2px; }
.card > p { font-size: 0.88rem; margin: 0 0 6px; }
.card > p b { color: var(--ink); }
.strip { position: relative; border-bottom: 1px solid var(--muted); margin: 6px 6px 0; }
.strip i { position: absolute; width: 9px; height: 9px; margin-left: -4.5px;
  border-radius: 50%; background: var(--ink-2); box-sizing: border-box; }
.strip i.off { background: transparent; border: 1.5px solid var(--muted); }
.strip i.ref { background: var(--muted); border-radius: 1px; transform: rotate(45deg) scale(.85); }
.strip s { position: absolute; top: -4px; bottom: 0; width: 0; }
s.now { border-left: 2px dashed var(--muted); }
s.med { border-left: 2px solid var(--ticker); }
.ends { display: flex; justify-content: space-between; gap: 10px; font-size: 0.75rem;
  color: var(--muted); margin: 4px 0 10px; font-variant-numeric: tabular-nums; }
.ends s { display: inline-block; height: 10px; margin: 0 5px 0 8px; vertical-align: -1px; }
/* The range chart in "At a glance". */
.rb { display: block; position: relative; height: 20px; min-width: 200px; }
.rb i { position: absolute; }
i.all { height: 4px; border-radius: 2px; background: var(--muted); opacity: .45; }
i.half { height: 10px; border-radius: 4px; background: var(--muted); }
.rb i.all { top: 8px; }
.rb i.half { top: 5px; }
.rb s { position: absolute; top: 0; bottom: 0; width: 0; margin-left: -1px; }
.rb s.now { border-color: var(--ink); }
.rb s.med { border-left-width: 3px; }
.glance td { vertical-align: middle; }
.glance th:nth-child(3) { width: 36%; }
.card > p.note { font-size: 0.78rem; }
.card .key { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 0.75rem;
  color: var(--muted); margin: 8px 0 4px; }
.key s { display: inline-block; height: 10px; margin-right: 5px; vertical-align: -1px; }
.key s.now { border-color: var(--ink); }
.key i { display: inline-block; width: 18px; margin-right: 5px; vertical-align: middle; }
/* Asset cards sit two to a row. One whose list of calls is open takes the full width, and
   the others close up around it. */
.pairs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px;
  grid-auto-flow: dense; margin-bottom: 12px; }
.pairs > .card { margin: 0; }
.pairs > .wide, .pairs > .card:has(> details[open]) { grid-column: 1 / -1; }
@media (max-width: 700px) {
  .pairs { grid-template-columns: minmax(0, 1fr); }
}
.st { color: var(--muted); white-space: nowrap; }
.st.yes, .st.watch { color: var(--ink); font-weight: 600; }
@media (max-width: 600px) {
  .ends { flex-wrap: wrap; }
  /* Short cells sit two to a line, so a row takes half the height. */
  .tw.duo tr { display: grid; grid-template-columns: 1fr 1fr; gap: 0 10px; }
  .tw.duo td.k, .tw.glance td:has(.rb) { grid-column: 1 / -1; }
  .tw.glance td:has(.rb) { order: 1; }
}
"""
