"""The consensus snapshot: what the average investor and the financial media think this week.

A monitor site of its own, consensus.bluemagicai.com, published like surveys. and
internals.: this module renders static HTML, and dbmf-tracker's publish_pages.py pushes it
to the public consensus-dashboard Pages repo (scripts/publish_consensus.sh, by cron on the
VPS; docs/consensus-publishing.md). The app's /consensus only 301s there.

The other monitors read a fund's book or the tape; this one reads the crowd: about 40
newsletters, mainstream outlets, YouTube channels, TV shows and retail surveys, scored
once a week, so the page can say where the herd leans and which leg of it is most crowded.

**The data is one JSON file per week, in `consensus/` at the repo root**
(`consensus/YYYY-MM-DD.json`, the week's end date in the name). The snapshot is
assembled outside this app, and the file is the whole contract between that weekly job
and this page: a new week is a new file committed to the repo; the publish job renders
every week and pushes when anything changed.

**The site's files.** `index.html` is the newest week; every older week is
`week-YYYY-MM-DD.html` beside it. Each page carries a "Week N – date" dropdown over all of
them (the ISO week number of each snapshot's date), which navigates with a one-line onchange and lists the
same links in a <noscript> for a reader without script.

What the page computes rather than reads: the agreement chart, the per-source chart and
the camp scores and counts all come from the file's `stances` rows (one per source and asset,
scored -2 to +2), so the three cannot disagree with each other. Everything else is prose
and tables the weekly job wrote, rendered as given. No plotly. It wears the monitors'
header and colours (`sentiment_static.base_css`, `site_nav`).
"""
from __future__ import annotations

import html
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import Path

import consensus_outlook
import consensus_timeline
from components import sentiment_static as ss

#: Where the weekly files live. CONSENSUS_DIR overrides it (tests, a hand preview).
DEFAULT_DIR = Path(__file__).resolve().parent.parent / "consensus"
WEEK_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SCHEMA = 1
#: The consensus email's signup page (routing.CONSENSUS_SUBSCRIBE_PATH on the app); the
#: header of every week links it.
SUBSCRIBE_URL = "https://bluemagicai.com/subscribe/consensus"
#: This site's name in the monitors row (`sentiment_static.SITES`).
SITE_NAME = "Consensus"

#: Stance colours: green for the bulls, red for the bears, the monitors' muted grey
#: for neutral. Chosen to read on the monitors' dark surface at 4.5:1 or better.
POS, NEG, NEU = "#5fb37a", "#e0705f", ss.MUTED

#: The camps in the order the page shows them, and the order of the per-source chart.
#: A camp the week's rows do not use is left out; one not listed here goes last.
CAMP_ORDER = ("Mainstream media", "Newsletters", "YouTube", "TV and podcasts", "Retail social")

#: Below this share the top side is not a consensus: the asset reads "Split" (the same
#: line as the scoreboard's "Low" agreement).
SPLIT_BELOW = 0.55
#: An asset fewer sources than this spoke to is "thin": greyed and listed last in the
#: agreement chart, because 100% of two voices is not agreement.
THIN_SOURCES = 5


def data_dir():
    return Path(os.environ.get("CONSENSUS_DIR") or DEFAULT_DIR)


def weeks():
    """Every week with a file, newest first."""
    d = data_dir()
    if not d.is_dir():
        return []
    return sorted((p.stem for p in d.glob("*.json") if WEEK_RE.match(p.stem)), reverse=True)


def load(week):
    """The week's snapshot as a dict, or None when there is no such file."""
    if not WEEK_RE.match(str(week)):
        return None
    path = data_dir() / f"{week}.json"
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def midweek_for(week):
    """The midweek check that follows `week`, or None: the newest file in the data
    folder's `midweek/` whose `since` is that week. A midweek check is a partial,
    Monday-to-Wednesday read filed between two Sundays. It is not a week: it has no file
    of its own on the site and the year page never sees it."""
    d = data_dir() / "midweek"
    if not d.is_dir():
        return None
    for path in sorted((p for p in d.glob("*.json") if WEEK_RE.match(p.stem)), reverse=True):
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict) and doc.get("since") == week:
            return doc
    return None


# --- what the page computes from the stance rows ---------------------------------

def _split_label(bull, neutral, bear):
    """What to call an asset with no majority, so a bare "Split" never hides a lean: mostly
    neutral when neutral is the biggest group, otherwise which way the rest tilt."""
    if neutral > bull and neutral > bear:
        return "Mostly neutral"
    if bull > bear:
        return "Split, leans bullish"
    if bear > bull:
        return "Split, leans bearish"
    return "Split"


def agreement(stances):
    """Per asset: how many sources, how they split, the majority side and its share.

    Every source counts at its own stated view, the three voices the fades card calls
    out included: they are part of the crowd like anyone else. A tie, or a top side under
    SPLIT_BELOW, is "Split". Sorted from the most to the least agreement, then by source
    count, with thin assets (fewer than THIN_SOURCES sources) last.
    """
    by_asset = defaultdict(lambda: [0, 0, 0])
    for r in stances:
        s = r.get("stance", 0)
        by_asset[r["asset"]][0 if s > 0 else 1 if s == 0 else 2] += 1
    out = []
    for asset, (bull, neutral, bear) in by_asset.items():
        n = bull + neutral + bear
        top = max(bull, neutral, bear)
        sides = [name for name, v in (("Bullish", bull), ("Neutral", neutral),
                                      ("Bearish", bear)) if v == top]
        share = top / n if n else 0.0
        majority = sides[0] if len(sides) == 1 and share >= SPLIT_BELOW else "Split"
        out.append({"asset": asset, "n": n, "bull": bull, "neutral": neutral, "bear": bear,
                    "majority": majority, "share": share, "thin": n < THIN_SOURCES,
                    "label": _split_label(bull, neutral, bear) if majority == "Split"
                    else majority})
    out.sort(key=lambda a: (a["thin"], -a["share"], -a["n"], a["asset"]))
    return out


def camp_means(stances):
    """(assets, camps, {(asset, camp): (mean, n)}), assets in agreement order."""
    cells = defaultdict(list)
    for r in stances:
        cells[(r["asset"], r["group"])].append(r.get("stance", 0))
    assets = [a["asset"] for a in agreement(stances)]
    used = {r["group"] for r in stances}
    camps = [c for c in CAMP_ORDER if c in used] + sorted(used - set(CAMP_ORDER))
    return assets, camps, {k: (sum(v) / len(v), len(v)) for k, v in cells.items()}


def headline_only(row):
    """True for a score that rests on headlines or titles alone, not a full read. It counts
    like any other score; the page only marks it, so a thin 0 is not mistaken for a
    considered neutral."""
    return row.get("basis") == "headlines"


def source_stances(stances, asset):
    """[(camp, source, stance, headline_only)] for one asset, by camp then most bullish
    first."""
    rank = {c: i for i, c in enumerate(CAMP_ORDER)}
    rows = [(r["group"], r["source"], r.get("stance", 0), headline_only(r))
            for r in stances if r["asset"] == asset]
    return sorted(rows, key=lambda r: (rank.get(r[0], 99), -r[2], r[1]))


# --- rendering -------------------------------------------------------------------

def _e(text):
    return html.escape(str(text), quote=True)


def _tone(text):
    """'pos', 'neg' or '' for a cell, from its leading marker or its first word."""
    t = str(text).strip()
    if "🟢" in t and "🔴" in t:
        return ""  # a cell that says both must not be painted one colour
    if t.startswith("🟢"):
        return "pos"
    if t.startswith("🔴"):
        return "neg"
    low = t.lower()
    if low.startswith(("bullish", "lean bullish", "buy")):
        return "pos"
    if low.startswith(("bearish", "lean bearish", "sell")):
        return "neg"
    return ""


#: Markers the weekly file writes, and the class of the small dot the page draws instead:
#: emoji are far brighter than anything else on the page.
DOTS = (("🟢", "pos"), ("🔴", "neg"), ("🟡", "neu"))


def _dots(escaped):
    """Escaped text with its 🟢 🔴 🟡 markers drawn as small dots in the page's own muted
    green, red and grey."""
    for emoji, cls in DOTS:
        escaped = escaped.replace(emoji, f'<i class="nd {cls}"></i>')
    return escaped


def _camp_call(text):
    """(html, qualifier) for one camp's written call in the agreement table.

    Every call gets a dot of the same kind: green, red, or grey for neutral and split
    (the dot is added when the words carry none). "No read" and neutral calls are greyed.
    A trailing "(Nathan only)" is split off as the qualifier, to be printed small under
    the call; "(1 voice)" is dropped, since the source count under the call says it."""
    text = str(text).strip()
    if text.lower().startswith("no read"):
        return f'<span class="nt">{_e(text)}</span>', ""
    qual = ""
    m = re.match(r"^(.*?)\s*\(([^()]*)\)$", text)
    if m:
        text, qual = m.group(1), m.group(2)
        if re.fullmatch(r"\d+ (voice|source)s?", qual):
            qual = ""
    text = text.replace("⚖️", "").replace("⚖", "").strip()
    low = text.lower()
    if not any(e in text for e, _ in DOTS):
        mark = ("🟢" if "bullish" in low else "🔴" if "bearish" in low
                else "🟡" if "neutral" in low or "split" in low else "")
        text = f"{mark} {text}".strip()
    out = _dots(_e(text))
    if "neutral" in low:
        out = f'<span class="nt">{out}</span>'
    return out, qual


def _table(t, tone_cols=(), first_strong=True):
    """A {"columns", "rows"} block as a scrollable table. `tone_cols` are the column
    indexes tinted green or red by their content."""
    head = "".join(f"<th>{_e(c)}</th>" for c in t["columns"])
    body = []
    for row in t["rows"]:
        cells = []
        for i, c in enumerate(row):
            cls = []
            if i in tone_cols and _tone(c):
                cls.append(_tone(c))
            if i == 0 and first_strong:
                cls.append("k")
            attr = f' class="{" ".join(cls)}"' if cls else ""
            label = _e(t["columns"][i]) if i < len(t["columns"]) else ""
            cells.append(f'<td{attr} data-l="{label}">{_dots(_e(c))}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    note = f'<p class="note">{_e(t["note"])}</p>' if t.get("note") else ""
    return (f'<div class="tw"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>{note}')


def _bullets(items):
    if not items:
        return ""
    return "<ul>" + "".join(f"<li>{_dots(_bold_lead(i))}</li>" for i in items) + "</ul>"


def _bold_lead(text):
    """'Label: rest' with the label in bold, when the label is short."""
    text = str(text)
    head, sep, rest = text.partition(":")
    if sep and 0 < len(head) <= 48 and rest.strip():
        return f"<b>{_e(head)}:</b>{_e(rest)}"
    return _e(text)


def _card(title, body, sub=None, cls="", sid=None, closed=False):
    """One section card. `closed` folds everything under the title until it is clicked."""
    sub = f'<p class="lede">{_e(sub)}</p>' if sub else ""
    anchor = f' id="{sid}"' if sid else ""
    if closed:
        return (f'<section{anchor} class="card {cls}"><details class="sect">'
                f'<summary><h2>{_e(title)}</h2></summary>{sub}{body}</details></section>')
    return f'<section{anchor} class="card {cls}"><h2>{_e(title)}</h2>{sub}{body}</section>'


CONVICTION_NOTE = ("Conviction is the herd's, not ours: how one-sided the voices are on that "
                   "asset. High means 70% or more lean the same way, Medium 55% to 70%, Low "
                   "below that; Thin means fewer than five voices covered it.")


def conviction(stances, asset):
    """High / Medium / Low / Thin for one asset, by the same cut-offs as the Agreement
    table: the share of its sources on the largest side (bullish, neutral or bearish).
    None when no source scored the asset."""
    sides = [0, 0, 0]
    for r in stances or []:
        if r.get("asset") == asset:
            sides[0 if r["stance"] > 0 else 1 if r["stance"] == 0 else 2] += 1
    n = sum(sides)
    if not n:
        return None
    if n < 5:
        return "Thin"
    share = max(sides) / n
    return "High" if share >= 0.70 else "Medium" if share >= 0.55 else "Low"


def herd_conviction(table, stances):
    """The herd trader table with its Conviction column filled from the scores. A row is
    matched to the scored asset its Position cell names (the longest name it contains);
    a row that names none keeps what was written. Returns (table, how many were filled)."""
    cols = list(table.get("columns") or [])
    if "Conviction" not in cols or "Position" not in cols:
        return table, 0
    ci, pi = cols.index("Conviction"), cols.index("Position")
    assets = sorted({r["asset"] for r in stances or []}, key=len, reverse=True)
    rows, filled = [], 0
    for row in table.get("rows") or []:
        row = list(row)
        where = str(row[pi]).lower()
        asset = next((a for a in assets if a.lower() in where), None)
        level = conviction(stances, asset) if asset else None
        if level and ci < len(row):
            row[ci] = level
            filled += 1
        rows.append(row)
    return dict(table, rows=rows), filled


def _agreement_table(stances, sb=None, note=None):
    """How much the herd agrees, one row per scored asset: the majority and its share,
    the bull / neutral / bear counts, then one cell per camp.

    The camp cells come from the week's `scoreboard` block when there is one: its written
    call for that camp, with the camp's computed mean stance and the
    source count under the words. `sb["row_assets"]` names, per written row, the asset in
    `stances` it is about, and `sb["camp_groups"]` maps each camp column's header to the
    `group` it averages. Calls are drawn by `_camp_call`. A written row with no asset (Fed policy) is not a table row: it
    is printed as a line under the table. Without a scoreboard block the camp cells carry
    the numbers alone."""
    sb = sb or {}
    cols = sb.get("columns") or []
    groups = sb.get("camp_groups") or {}
    rows = sb.get("rows") or []
    row_assets = list(sb.get("row_assets") or [None] * len(rows))
    written = {asset: row for row, asset in zip(rows, row_assets) if asset}
    loose = [row for row, asset in zip(rows, row_assets) if not asset]
    _, camps, cells = camp_means(stances)
    camp_cols = ([(c, groups[c], i) for i, c in enumerate(cols) if c in groups]
                 or [(c, c, None) for c in camps])
    head = "<th>Asset</th><th>Agreement</th>" + "".join(
        f"<th>{_e(c)}</th>" for c, _, _ in camp_cols)
    body = []
    for a in agreement(stances):
        n = a["n"]
        maj = {"Bullish": "pos", "Bearish": "neg"}.get(a["majority"], "")
        label = (a["label"] if a["majority"] == "Split"
                 else f'{a["majority"]} {round(100 * a["share"])}%')
        few = " · few sources" if a["thin"] else ""
        tds = [f'<td class="k">{_e(a["asset"])}</td>',
               f'<td class="ag"><b class="am {maj}">{_e(label)}</b>'
               f'<small>{a["bull"]} / {a["neutral"]} / {a["bear"]} of {n}{few}</small></td>']
        row = written.get(a["asset"])
        for col, group, i in camp_cols:
            cell = cells.get((a["asset"], group))
            text = row[i] if row is not None and i is not None and i < len(row) else ""
            shown, qual = _camp_call(text) if text else ("", "")
            sub = [qual] if qual else []
            if cell:
                mean, k = cell
                sub.append(f'{"0.0" if round(mean, 1) == 0 else f"{mean:+.1f}"} · {k} src')
            elif not shown:
                shown = '<span class="none">·</span>'
            small = f'<small>{_e(" · ".join(sub))}</small>' if sub else ""
            tds.append(f'<td class="cc" data-l="{_e(col)}">{shown}{small}</td>')
        body.append(f'<tr{" class=" + chr(34) + "thin" + chr(34) if a["thin"] else ""}>'
                    + "".join(tds) + "</tr>")
    lines = []
    for row in loose:  # Fed policy and the like: a call with no scores behind it
        call = row[1] if len(row) > 1 else ""
        why = row[-1] if cols and cols[-1] == "Why" and len(row) == len(cols) else ""
        lines.append(f'<p class="fedline"><b>{_e(row[0])}:</b> {_e(call)}'
                     f'{". " + _e(why) if why else ""}</p>')
    how = [
        "Agreement is the share of the sources that spoke to the asset this week on the "
        "majority side; the counts under it are bullish / neutral / bearish.",
        "Under 55% on one side there is no majority, so the label gives the lean instead.",
        f"Assets with fewer than {THIN_SOURCES} sources are greyed and listed last.",
        "Camp cells: the camp's call, with its average score (−2 very bearish to +2 very "
        "bullish) and the number of sources under it.",
        '"No read", or a dot: no outlet in that camp gave a view that could be scored.',
    ] + [x for x in (sb.get("note"), note) if x]
    fold = ('<details class="fold how"><summary>How to read this</summary><ul>'
            + "".join(f"<li>{_e(x)}</li>" for x in how) + "</ul></details>")
    return (f'<div class="tw"><table class="score"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>' + "".join(lines)
            + '<p class="legend">Under each call: the bull / neutral / bear count, or the '
              'camp\'s average score (−2 to +2) and its number of sources.</p>' + fold)


def _two_columns(camps):
    """`camps` ([(camp, rows)]) cut into two runs of whole camps, in order, at the point
    that leaves the taller run shortest. One camp alone comes back as a single run."""
    if len(camps) < 2:
        return [camps]
    # A camp's heading takes about the height of a row and a half.
    sizes = [len(rows) + 1.5 for _, rows in camps]
    cut = min(range(1, len(camps)), key=lambda i: max(sum(sizes[:i]), sum(sizes[i:])))
    return [camps[:cut], camps[cut:]]


def _diverging_chart(stances, asset):
    """Each source's stance as a bar either side of zero, grouped by camp: two columns of
    whole camps, each with its own scale, stacked back into one on a narrow screen."""
    rows = source_stances(stances, asset)
    camps = [(camp, list(run)) for camp, run in groupby(rows, key=lambda r: r[0])]
    cols = "".join(f'<div class="dc">{_diverging_rows(col)}</div>' for col in _two_columns(camps))
    thin = sum(1 for r in rows if r[3])
    key = (f'<p class="note"><i class="hk"></i> Hollow marks: {thin} of these scores rest on '
           'headlines or titles only, not a full read. They count the same; a 0 there means '
           'the headlines were mixed.</p>' if thin else "")
    return f'<div class="div">{cols}</div>{key}'


def _diverging_rows(camps):
    """One column of the per-source chart: its camps' rows, then the scale."""
    rows = []
    last = None
    for camp, source, s, weak in (r for _, run in camps for r in run):
        if camp != last:
            rows.append(f'<div class="dg">{_e(camp)}</div>')
            last = camp
        side = "pos" if s > 0 else "neg" if s < 0 else "neu"
        width = 50 * abs(s) / 2
        left = 50 if s >= 0 else 50 - width
        hollow = " hollow" if weak else ""
        bar = (f'<i class="{side}{hollow}" style="left:{left:.0f}%;'
               f'width:{max(width, 1.2):.0f}%"></i>'
               if s else f'<i class="neu dot{hollow}" style="left:50%"></i>')
        tag = '<em class="hl" title="Scored from headlines or titles only">headlines</em>' \
            if weak else ""
        rows.append(f'<div class="dr"><span class="dn"><span>{_e(source)}</span>{tag}</span>'
                    f'<span class="track">{bar}</span><span class="dv">{f"{s:+d}" if s else "0"}</span></div>')
    axis = ('<div class="dr axis"><span class="dn"></span><span class="track">'
            '<b style="left:0">−2 bearish</b><b style="left:50%">0</b>'
            '<b style="right:0">+2 bullish</b></span><span class="dv"></span></div>')
    return "".join(rows) + axis


def _beside(b, stances, focus):
    """Three reads side by side, under the bottom line: what the scored media voices say
    about `focus` (computed from the stance rows), then the week's file's own tiles for
    the reads that are NOT in the score: retail surveys, Wall Street targets and the like.
    They sit beside the headline, never inside it, so the gap between what the crowd is
    told and what it does stays visible."""
    tiles = []
    a = next((x for x in agreement(stances) if x["asset"] == focus), None)
    if a:
        tone = {"Bullish": "pos", "Bearish": "neg"}.get(a["majority"], "")
        read = a["label"]
        tiles.append((f"Media and commentary on {focus}", read, tone,
                      f'{a["bull"]} bullish, {a["neutral"]} neutral, {a["bear"]} bearish of '
                      f'{a["n"]} scored voices. This is the headline score.', ""))
    for t in b.get("tiles", []):
        link = t.get("link") if isinstance(t.get("link"), dict) else None
        more = (f'<p class="more"><a href="{_e(link["url"])}">{_e(link["label"])} &rarr;</a></p>'
                if link and link.get("url") and link.get("label") else "")
        tiles.append((t.get("name", ""), t.get("read", ""), _tone(t.get("read", "")),
                      t.get("note", ""), more))
    html_ = "".join(
        f'<div class="tile"><div class="tn">{_e(n)}</div>'
        f'<div class="tr {tone}">{_e(r)}</div><div class="tt">{_e(note)}</div>{more}</div>'
        for n, r, tone, note, more in tiles)
    return _card(b.get("title") or "Commentary vs surveys and Wall Street",
                 f'<div class="tiles">{html_}</div>'
                 + (f'<p class="note">{_e(b["note"])}</p>' if b.get("note") else ""),
                 sub=b.get("intro"), closed=True)


def _short_date(day):
    d = datetime.strptime(day, "%Y-%m-%d")
    return f"{d:%b} {d.day}"


def _contracts(n):
    """A contract count to the nearest thousand: 203136 is '203,000'."""
    return f"{round(abs(n), -3):,}"


def _funds_cell(f, prev):
    """Managed money's net position in one crop, from the numbers in the week's file: the
    side and size, the change since the weekly report before (`prev`, its date), and a
    line marking where that sits between the lowest and highest net of three years."""
    net, before = f["net"], f["net"] - f["change"]
    side = "long" if net > 0 else "short"
    if net == 0:
        head = "Flat"
    else:
        head = f"Net {side} {_contracts(net)}"
    if before * net < 0:
        moved = f'was net {"long" if before > 0 else "short"} {_contracts(before)} on {prev}'
    elif abs(f["change"]) < 500:
        moved = f"little changed since {prev}"
    else:
        more = "more" if abs(net) > abs(before) else "less"
        moved = f'{_contracts(f["change"])} {more} {side if net else "exposed"} than {prev}'
    span = f["high"] - f["low"]
    at = 100 * (net - f["low"]) / span if span else 50
    ends = [f'{"+" if v > 0 else "−" if v < 0 else ""}{_contracts(v)}' for v in (f["low"], f["high"])]
    return (f'<b>{head}</b><small>{_e(moved)}</small>'
            f'<span class="rng" role="img" aria-label="{at:.0f}% of the way from the lowest to '
            f'the highest net position of the last three years"><i style="left:{at:.0f}%"></i></span>'
            f'<small class="ends"><span>{ends[0]}</span><span>3-yr range</span>'
            f'<span>{ends[1]}</span></small>')


#: An analyst's lean on a crop, and the dot it is drawn with.
LEANS = {"bullish": "pos", "neutral": "neu", "bearish": "neg"}


def _analysts_cell(analysts):
    """What the grain analysts said about one crop: a count of the leans, so agreement
    shows at a glance, and one line each folded under it. Someone with no view that week is not listed."""
    if not analysts:
        return '<span class="nt">No views this week</span>'
    n = Counter(x["lean"] for x in analysts)
    tally = ", ".join(f"{n[lean]} {lean}" for lean in LEANS if n[lean])
    lines = "".join(
        f'<p class="an"><i class="nd {LEANS[x["lean"]]}" role="img" aria-label="{x["lean"]}"></i>'
        f'<b>{_e(x["name"])}</b>{" (" + _e(x["show"]) + ")" if x.get("show") else ""}: '
        f'{_e(x["view"])}</p>' for x in analysts)
    return f"<details><summary>{tally}</summary>{lines}</details>"


def _ags(a):
    """The grain markets, beside the consensus and never in it: per crop, what USDA's
    monthly supply and demand report says, how funds are positioned (CFTC), and what a
    handful of grain analysts make of it. They are specialists, not the crowd this page
    measures, so nothing here is a stance row."""
    usda, prev = a["usda"], _short_date(a["funds_prev"])
    cols = ["Crop", f'USDA report, {_short_date(usda["date"])}',
            f'Funds, {_short_date(a["funds_date"])}', "What analysts say"]
    rows = []
    for c in a["crops"]:
        price = f'<small>{_e(c["price"])}</small>' if c.get("price") else ""
        rows.append(f'<tr><td class="k">{_e(c["crop"])}{price}</td>'
                    f'<td data-l="{_e(cols[1])}">{_e(c["usda"])}</td>'
                    f'<td class="fu" data-l="{_e(cols[2])}">{_funds_cell(c["funds"], prev)}</td>'
                    f'<td class="ans" data-l="{_e(cols[3])}">{_analysts_cell(c["analysts"])}</td></tr>')
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    due = f' The next one is due {_short_date(usda["next"])}.' if usda.get("next") else ""
    links = " · ".join(f'<a href="{_e(x["url"])}" rel="noopener">{_e(x["label"])}</a>'
                       for x in a.get("links", []))
    return _card(
        "Ags: corn, soybeans and wheat",
        f'<div class="tw"><table class="ags"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>' + _bullets(a.get("bullets"))
        + '<p class="note">Not part of the consensus score. Funds are managed money, futures '
          'and options combined, in contracts. USDA\'s supply and demand report (WASDE) is '
          f'monthly.{due}' + (f' {_e(a["note"])}' if a.get("note") else "") + "</p>"
        + (f'<p class="note">Sources: {links}</p>' if links else ""),
        sub=a.get("intro"), sid="ags")


def _scores_fold(stances, links):
    """Every score behind the page, one row per source, so a reader can check a call:
    the source (linked when the week's `source_links` has it), its camp, and each asset
    it was scored on."""
    rank = {c: i for i, c in enumerate(CAMP_ORDER)}
    by = defaultdict(list)
    camp = {}
    weak = set()
    for r in stances:
        by[r["source"]].append((r["asset"], r.get("stance", 0)))
        camp[r["source"]] = r["group"]
        if headline_only(r):
            weak.add(r["source"])
    rows = []
    for src in sorted(by, key=lambda s_: (rank.get(camp[s_], 99), s_)):
        url = links.get(src)
        name = (f'<a href="{_e(url)}" rel="noopener">{_e(src)}</a>' if url else _e(src))
        scores = " · ".join(
            f'<span class="{"pos" if v > 0 else "neg" if v < 0 else ""}">{_e(a)} '
            f'{f"{v:+d}" if v else "0"}</span>' for a, v in by[src])
        if src in weak:
            name += ' <em class="hl">headlines</em>'
        rows.append(f'<tr><td class="k" data-l="Source">{name}</td>'
                    f'<td data-l="Camp">{_e(camp[src])}</td>'
                    f'<td data-l="Scores">{scores}</td></tr>')
    return ('<details class="fold"><summary>Every score, by source</summary>'
            '<div class="tw"><table><thead><tr><th>Source</th><th>Camp</th>'
            '<th>Scores (−2 to +2)</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div></details>')


def _pretty(week):
    d = datetime.strptime(week, "%Y-%m-%d")
    return f"{d:%b} {d.day}, {d:%Y}"


def week_label(week, all_weeks=None):
    """'Week 51 – Dec 16, 2026': the ISO week number of the snapshot's date, then the
    date, whose year tells one year's week 51 from the next."""
    d = datetime.strptime(week, "%Y-%m-%d").date()
    return f"Week {d.isocalendar()[1]} – {_pretty(week)}"


def _midweek(m):
    """The midweek check, under the bottom line of the Sunday it follows: which calls
    have moved since then, and what has not. Marked as a partial read throughout."""
    try:
        day = datetime.strptime(m["date"], "%Y-%m-%d")
        when = f"{day:%a %b} {day.day}"
    except (KeyError, ValueError):
        when = str(m.get("date", ""))
    changes = m.get("changes") or []
    body = f'<p>{_e(m["summary"])}</p>' if m.get("summary") else ""
    if changes:
        body += _table({"columns": ["Asset", "Sunday", "Midweek", "What changed"],
                        "rows": [[c.get("asset", ""), c.get("was", ""), c.get("now", ""),
                                  c.get("why", "")] for c in changes]}, tone_cols=(1, 2))
    else:
        body += '<p class="quiet">No call has flipped since Sunday.</p>'
    if m.get("holding"):
        body += f'<p class="hold"><b>Holding:</b> {_e(m["holding"])}</p>'
    body += _bullets(m.get("watch"))
    read = (f' from {m["read"]} of {m["of"]} voices' if m.get("read") and m.get("of") else "")
    body += (f'<p class="note">A partial read of {_e(m.get("period") or "the week so far")}'
             f'{read}. The scores and tables below are still Sunday\'s; the next full '
             'snapshot is on Sunday.'
             + (f' {_e(m["note"])}' if m.get("note") else "") + '</p>')
    n = len(changes)
    tag = f'{n} call{"s" if n != 1 else ""} moved' if n else "no change"
    return (f'<section class="card mid" id="midweek"><h2>Midweek check · {_e(when)}'
            f' <span class="lean">{tag}</span></h2>{body}</section>')


def file_name(week, all_weeks):
    """The week's file on the site: index.html for the newest, week-<date>.html else."""
    return "index.html" if all_weeks and week == all_weeks[0] else f"week-{week}.html"


def _href(week, all_weeks):
    return "./" if file_name(week, all_weeks) == "index.html" else file_name(week, all_weeks)


#: The Export PDF button and the script behind it. The browser's own print dialog makes
#: the PDF (Save as PDF); the print rules in `CSS` turn the page light, keep the coloured
#: dots (browsers drop background colours when printing unless told not to, which is how
#: the dots went missing), hide the navigation and open every fold. The script opens the
#: folds for the print and closes them again after, and names the file after the week.
EXPORT_BUTTON = ('<button type="button" class="pdf" id="export-pdf" '
                 'title="Save this week as a PDF (choose Save as PDF in the print dialog)">'
                 'Export PDF</button>')

def _nav():
    """The monitors row and, after it, the script it needs: on a phone the row scrolls
    and the script brings this page's entry into view, and it wires the "?" help."""
    return ss.site_nav(SITE_NAME) + f"<script>{ss.NAV_JS}</script>"


EXPORT_SCRIPT = """<script>
(function () {
  var opened = [], title = document.title;
  window.addEventListener("beforeprint", function () {
    opened = [].filter.call(document.querySelectorAll("details:not([open])"),
                            function (d) { d.open = true; return true; });
    var w = document.querySelector("main").getAttribute("data-week");
    if (w) document.title = "consensus-snapshot-" + w;
  });
  window.addEventListener("afterprint", function () {
    opened.forEach(function (d) { d.open = false; });
    opened = [];
    document.title = title;
  });
  var b = document.getElementById("export-pdf");
  if (b) b.addEventListener("click", function () { window.print(); });
})();
</script>"""

#: Commentary vs surveys, Key numbers, Catalysts ahead, Details and Coverage start folded
#: (Matt, Dec 22 and 23). A link to a folded section (the jump bar, or an address ending in
#: #coverage) opens it, so it never lands on a bare title.
OPEN_SCRIPT = """<script>
(function () {
  function openFor(hash) {
    var s = hash && document.getElementById(hash.slice(1));
    if (!s) return;
    // The section's own fold, or each card's when it is a pair (#numbers).
    [].forEach.call(s.querySelectorAll(":scope > details.sect, :scope > .card > details.sect"),
                    function (d) { d.open = true; });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    if (a) openFor(a.getAttribute("href"));
  });
  window.addEventListener("hashchange", function () { openFor(location.hash); });
  openFor(location.hash);
})();
</script>"""


def _week_nav(week, all_weeks):
    """The history dropdown, newest first, and the Export PDF button."""
    if not all_weeks:
        return f'<div class="weeks">{EXPORT_BUTTON}</div>'
    opts = "".join(
        f'<option value="{_href(w, all_weeks)}"{" selected" if w == week else ""}>'
        f'{_e(week_label(w, all_weeks))}</option>' for w in all_weeks)
    links = " · ".join(f'<a href="{_href(w, all_weeks)}">{_e(week_label(w, all_weeks))}</a>'
                       for w in all_weeks)
    return ('<div class="weeks"><label for="week">Snapshot</label>'
            f'<select id="week" onchange="location.href=this.value">{opts}</select>'
            f'<noscript><p>{links}</p></noscript>{EXPORT_BUTTON}</div>')


def _header(doc):
    period = doc.get("period") or _pretty(doc["week"])
    asof = f"Week of <b>{_e(period)}</b>"
    if doc.get("built_from"):
        asof += f"<br>Built from the {_e(doc['built_from'])}"
    asof += f'<br><a class="mail" href="{SUBSCRIBE_URL}">Get it by email each Sunday</a>'
    return ('<header class="top"><div>'
            '<div class="eyebrow">Newsletters · mainstream media · YouTube · TV · retail surveys'
            ' · weekly</div>'
            '<h1><span class="tk">Consensus</span> what the herd thinks</h1>'
            f'</div><div class="asof">{asof}</div></header>')


#: The detail sections under the landing, in page order (Matt's order, Dec 17; Ags above
#: the surveys, Dec 23): id, the label in the jump bar. The landing itself (bottom line,
#: drivers, herd trader) comes first and is not in the bar.
SECTIONS = (("fades", "Favorite fades"), ("agreement", "Agreement"), ("camps", "Camp by camp"),
            ("ags", "Ags"), ("surveys", "Surveys"),
            ("numbers", "Numbers and catalysts"), ("details", "Details"),
            ("coverage", "Coverage"))


def _sections(doc, st):
    """{section id: html} for the detail sections this week has."""
    out = {}
    focus = doc.get("focus_asset", "US equities")

    if doc.get("fades"):
        f = doc["fades"]
        out["fades"] = _card("The contrarians' favorite fades",
                             _table(f["table"], tone_cols=(1, 2)) + _bullets(f.get("bullets")),
                             sub=f.get("intro"), sid="fades")

    if st:
        parts = [_card(
            "How much the herd agrees, asset by asset and camp by camp",
            _agreement_table(st, doc.get("scoreboard"), doc.get("agreement_note")),
            sub="Share of sources on the majority side, per asset, from this week's scored "
                "stances, then what each camp says.")]
        n = sum(1 for r in st if r["asset"] == focus)
        if n:
            parts.append(_card(f"Where each source stands on {focus}",
                               _diverging_chart(st, focus),
                               sub=f"Each source's stance this week, {n} sources, by camp."))
        out["agreement"] = f'<div id="agreement">{"".join(parts)}</div>'

    if doc.get("camps"):
        cards = []
        for c in doc["camps"]:
            body = (_table(c["table"]) if c.get("table") else "") + _bullets(c.get("bullets"))
            lean = f' <span class="lean {_tone(c.get("lean", ""))}">{_e(c["lean"])}</span>' \
                if c.get("lean") else ""
            link = c.get("link")
            link = (f'<p class="more"><a href="{_e(link["url"])}">{_e(link["label"])} &rarr;</a></p>'
                    if link and link.get("url") else "")
            cards.append(f'<div class="camp"><h3>{_e(c["name"])}{lean}</h3>{body}{link}</div>')
        out["camps"] = _card("Camp by camp: what each group said this week",
                             '<div class="camps">' + "".join(cards) + "</div>", sid="camps")

    # After the camps: the media read is established first, then the contrast.
    if doc.get("beside"):
        out["surveys"] = _beside(doc["beside"], st, focus).replace(
            "<section ", '<section id="surveys" ', 1)

    if doc.get("ags"):
        out["ags"] = _ags(doc["ags"])

    if doc.get("numbers") or doc.get("catalysts"):
        pair = ([_card("Key numbers", _table(doc["numbers"]), closed=True)] if doc.get("numbers") else []) \
            + ([_card("Catalysts ahead", _bullets(doc["catalysts"]), closed=True)]
               if doc.get("catalysts") else [])
        out["numbers"] = f'<div class="two" id="numbers">{"".join(pair)}</div>'

    if doc.get("details"):
        folds = "".join(f'<details class="fold"><summary>{_e(t["title"])}</summary>'
                        f'{_table(t)}</details>' for t in doc["details"])
        if st:
            folds = _scores_fold(st, doc.get("source_links") or {}) + folds
        out["details"] = _card("Details", folds, sub="Supporting tables. Open a heading.",
                               sid="details", closed=True)

    if doc.get("coverage"):
        out["coverage"] = _card("Coverage: which voices were read this week",
                                _table(doc["coverage"]), sid="coverage", closed=True)
    return out


def _jump_bar(present, year_link, outlook_year=None):
    """The row of section links under the title. It stays pinned while the page scrolls, so
    any section is one tap away; on a phone it is one line that swipes sideways."""
    links = "".join(f'<a href="#{sid}">{_e(label)}</a>' for sid, label in SECTIONS
                    if sid in present)
    year = ('<a class="yr" href="timeline.html">The year in stories &rarr;</a>'
            if year_link else "")
    if outlook_year:
        year = (f'<a class="yr" href="{consensus_outlook.page_name(outlook_year)}">'
                f'{outlook_year} outlook &rarr;</a>' + year.replace('class="yr"', 'class="yr2"'))
    if not links and not year:
        return ""
    return (f'<nav class="jump" aria-label="Sections"><span>Jump to</span>{links}{year}</nav>')


def render(doc, all_weeks=(), midweek=None, outlook_year=None):
    """One week's snapshot as a full HTML document: the landing (bottom line, what is
    driving the story, the herd as one trader), then the detail sections in `SECTIONS`
    order, with a pinned bar of links to them under the title. `midweek` is the midweek
    check that followed this week, when there is one: a card under the bottom line.
    `outlook_year` adds a link to that year's outlook page (consensus_outlook)."""
    week = doc["week"]
    st = doc.get("stances", [])
    blocks = _sections(doc, st)
    parts = [_nav(), _header(doc), _week_nav(week, list(all_weeks)),
             _jump_bar(blocks, bool(all_weeks), outlook_year)]

    parts.append(f'<section class="card bottom"><h2>Bottom line</h2>'
                 f'<p>{_e(doc["bottom_line"])}</p></section>')
    if midweek:
        parts.append(_midweek(midweek))

    if doc.get("drivers"):
        d = doc["drivers"]
        parts.append(_card("What's driving the story", _table(d["table"], tone_cols=(4,)),
                           sub=d.get("intro")))

    if doc.get("herd_trader"):
        h = doc["herd_trader"]
        table, filled = herd_conviction(h["table"], doc.get("stances"))
        body = (_table(table, tone_cols=(0,)) + _bullets(h.get("bullets"))
                + (f'<p class="note">{_e(CONVICTION_NOTE)}</p>' if filled else "")
                + (f'<p class="note">{_e(h["note"])}</p>' if h.get("note") else "")
                + ('<p class="note">Exact shares and voice counts for each asset are in '
                   '<a href="#agreement">Agreement</a>.</p>' if "agreement" in blocks else ""))
        parts.append(_card("If the herd were one trader", body, sub=h.get("summary")))

    if blocks:
        parts.append('<h2 class="divider"><span>The detail</span></h2>')
    parts += [blocks[sid] for sid, _ in SECTIONS if sid in blocks]

    src = []
    for s in doc.get("sources", []):
        src.append(f'<a href="{_e(s["url"])}" rel="noopener">{_e(s["label"])}</a>'
                   if s.get("url") else _e(s["label"]))
    parts.append('<footer><p>Stances are scored by Claude from what each source said this '
                 'week, from −2 (very bearish) to +2 (very bullish). This page describes what '
                 'others think; it is not advice.</p>'
                 + (f'<p>Main sources: {" · ".join(src)}</p>' if src else "") + "</footer>")

    title = f"Consensus snapshot, week of {doc.get('period') or _pretty(week)}"
    desc = doc["bottom_line"][:155]
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{_e(title)}</title><meta name="description" content="{_e(desc)}">'
            f'<style>{ss.base_css()}{CSS}</style></head>'
            f'<body><main data-week="{_e(week)}">{"".join(parts)}</main>'
            f'{EXPORT_SCRIPT}{OPEN_SCRIPT}</body></html>')


def write_site(out_dir):
    """Render every week into `out_dir`. Returns {file name: path}, newest first; empty
    when there are no weeks, so a caller can refuse to publish nothing."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    all_weeks = weeks()
    written = {}
    outlook_years = consensus_outlook.years(data_dir())
    newest_outlook = outlook_years[0] if outlook_years else None
    for week in all_weeks:
        path = out_dir / file_name(week, all_weeks)
        path.write_text(render(load(week), all_weeks, midweek_for(week), newest_outlook),
                        encoding="utf-8", newline="")
        written[path.name] = path
    # The newest week under its own dated name too, the same page as index.html: the
    # weekly email (consensus_email) links each week by that name, so a link in an old
    # email still opens the week it describes after a newer week takes index.html.
    if all_weeks:
        path = out_dir / f"week-{all_weeks[0]}.html"
        path.write_text(written["index.html"].read_text(encoding="utf-8"),
                        encoding="utf-8", newline="")
        written[path.name] = path
    # The year pages, after the weeks: the stories that lasted (consensus_timeline).
    if all_weeks:
        tl = consensus_timeline.build([load(w) for w in all_weeks])
        for year in tl.years:
            path = out_dir / consensus_timeline.page_name(year, tl.years)
            path.write_text(consensus_timeline.render(
                tl, year, nav=_nav(), base_css=ss.base_css() + CSS),
                encoding="utf-8", newline="")
            written[path.name] = path
    # The year-ahead outlook, one page per file in consensus/outlook/.
    if all_weeks:
        for year in outlook_years:
            path = out_dir / consensus_outlook.page_name(year)
            path.write_text(consensus_outlook.render(
                consensus_outlook.load(data_dir(), year), nav=_nav(),
                base_css=ss.base_css() + CSS), encoding="utf-8", newline="")
            written[path.name] = path
    return written


CSS = f"""
.card h2 {{ font-size: 1.05rem; font-weight: 600; margin-bottom: 6px; }}
.card .lede {{ font-size: 0.85rem; margin: 0 0 10px; }}
.card.bottom {{ border-left: 3px solid var(--ticker); }}
.card.mid {{ border-left: 3px solid var(--muted); }}
.card.mid > p {{ font-size: 0.9rem; color: var(--ink); margin: 0 0 8px; }}
.card.mid p.quiet {{ color: var(--ink-2); }}
.card.mid p.hold {{ color: var(--ink-2); margin: 8px 0 0; }}
.card.mid p.hold b {{ color: var(--ink); }}
.card.mid p.note {{ font-size: 0.78rem; color: var(--muted); margin: 8px 0 0; }}
.card.bottom p {{ color: var(--ink); font-size: 1rem; line-height: 1.55; margin: 0; }}
.tw {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: 0.85rem; }}
th {{ text-align: left; color: var(--muted); font-weight: 600; font-size: 0.75rem; text-transform: uppercase;
  letter-spacing: .04em; padding: 6px 8px; border-bottom: 1px solid var(--line); white-space: nowrap; }}
td {{ padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
td.k {{ color: var(--ink); font-weight: 600; }}
td.pos, .pos {{ color: {POS}; }}
td.neg, .neg {{ color: {NEG}; }}
.note {{ font-size: 0.78rem; color: var(--muted); margin: 8px 0 0; }}
ul {{ margin: 8px 0 0; padding-left: 20px; font-size: 0.88rem; line-height: 1.5; }}
li b {{ color: var(--ink); }}
.camps {{ columns: 340px; column-gap: 12px; }}
.camp {{ border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px;
  break-inside: avoid; margin: 0 0 12px; }}
.card.bottom p.note {{ font-size: 0.78rem; color: var(--muted); margin: 8px 0 0; line-height: 1.4; }}
.note a {{ color: var(--ink-2); }}
.camp h3 {{ color: var(--ink); font-size: 0.92rem; margin: 0 0 4px; }}
.camp .more, .tile .more {{ font-size: 0.82rem; margin: 8px 0 0; }}
.camp .more a, .tile .more a {{ color: var(--ticker); text-decoration: none; }}
.lean {{ font-weight: 400; font-size: 0.8rem; color: var(--muted); margin-left: 6px; }}
div.weeks {{ display: flex; align-items: center; gap: 8px; font-size: 13px; margin: -4px 0 12px; }}
div.weeks label {{ color: var(--muted); }}
div.weeks select {{ background: var(--surface); color: var(--ink); border: 1px solid var(--line);
  border-radius: 6px; padding: 4px 8px; font: inherit; }}
div.weeks select:focus-visible {{ outline: 2px solid var(--ticker); outline-offset: 1px; }}
div.weeks noscript p {{ margin: 0; }}
div.weeks a {{ color: var(--ink-2); }}
.asof a.mail {{ color: var(--ticker); text-decoration: none; }}
.asof a.mail:hover {{ text-decoration: underline; }}
button.pdf {{ margin-left: auto; background: var(--surface); color: var(--ink-2);
  border: 1px solid var(--line); border-radius: 6px; padding: 4px 10px; font: inherit;
  cursor: pointer; }}
button.pdf:hover {{ color: var(--ink); border-color: var(--muted); }}
button.pdf:focus-visible {{ outline: 2px solid var(--ticker); outline-offset: 1px; }}
nav.jump {{ position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 6px;
  align-items: center; padding: 8px 0; margin: 2px 0 10px; background: var(--page);
  border-bottom: 1px solid var(--line); font-size: 0.82rem; }}
nav.jump span {{ color: var(--muted); margin-right: 4px; text-transform: uppercase;
  letter-spacing: .05em; font-size: 0.7rem; }}
nav.jump a {{ color: var(--ink-2); text-decoration: none; border: 1px solid var(--line);
  border-radius: 999px; padding: 3px 11px; white-space: nowrap; }}
nav.jump a:hover, nav.jump a:focus-visible {{ color: var(--ink); border-color: var(--muted); }}
nav.jump a.yr {{ margin-left: auto; border-color: transparent; color: var(--ticker); }}
nav.jump a.yr2 {{ border-color: transparent; color: var(--ticker); }}
nav.jump a.yr:hover, nav.jump a.yr2:hover {{ text-decoration: underline; }}
[id] {{ scroll-margin-top: 56px; }}
html {{ scroll-behavior: smooth; }}
@media (prefers-reduced-motion: reduce) {{ html {{ scroll-behavior: auto; }} }}
h2.divider {{ display: flex; align-items: center; gap: 12px; margin: 26px 0 12px;
  font-size: 0.72rem; font-weight: 600; color: var(--muted); text-transform: uppercase;
  letter-spacing: .08em; }}
h2.divider::before, h2.divider::after {{ content: ""; flex: 1; height: 1px; background: var(--line); }}
/* Agreement: one stacked bar per asset. */
.two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 0 12px;
  align-items: start; }}
td.ag {{ min-width: 150px; }}
td.ag .am {{ font-weight: 600; color: var(--ink); }}
td.ag .am.pos {{ color: {POS}; }} td.ag .am.neg {{ color: {NEG}; }}
table.score tr.thin {{ opacity: 0.55; }}
table.score th {{ color: var(--ink); border-bottom: 1px solid var(--muted); }}
.nt {{ color: var(--muted); }}
details.fold.how {{ border-top: 0; padding: 2px 0 0; }}
details.fold.how summary {{ font-size: 0.78rem; color: var(--muted); }}
details.fold.how ul {{ font-size: 0.78rem; color: var(--ink-2); margin: 6px 0 0; }}
i.nd {{ display: inline-block; width: 0.8em; height: 0.8em; border-radius: 50%;
  margin-right: 2px; vertical-align: -1px; }}
.fedline {{ font-size: 0.85rem; color: var(--ink-2); margin: 10px 0 0; }}
.fedline b {{ color: var(--ink); }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }}
.tile {{ border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; }}
.tile .tn {{ font-size: 0.75rem; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
.tile .tr {{ font-size: 1.15rem; font-weight: 600; color: var(--ink); margin: 4px 0; }}
.tile .tr.pos {{ color: {POS}; }} .tile .tr.neg {{ color: {NEG}; }}
.tile .tt {{ font-size: 0.8rem; color: var(--ink-2); line-height: 1.4; }}
td a {{ color: var(--ink); }}
/* Ags: the fund cell's line runs from the 3-year low to the 3-year high. */
table.ags td {{ line-height: 1.45; }}
table.ags td small {{ display: block; font-weight: 400; font-size: 0.72rem; color: var(--ink-2); }}
table.ags td.fu {{ min-width: 190px; }}
table.ags td.ans {{ min-width: 280px; }}
table.ags td.ans summary {{ cursor: pointer; color: var(--ink); }}
table.ags p.an {{ margin: 5px 0 0; }}
table.ags p.an i.nd {{ margin-right: 6px; }}
table.ags p.an b {{ color: var(--ink); font-weight: 600; }}
table.ags td.fu b {{ color: var(--ink); font-weight: 600; }}
.rng {{ display: block; position: relative; height: 2px; margin: 9px 4px 6px; background: var(--muted); }}
.rng i {{ position: absolute; top: -4px; width: 10px; height: 10px; margin-left: -5px;
  border-radius: 50%; background: var(--ink); }}
table.ags td.fu small.ends {{ display: flex; justify-content: space-between; color: var(--muted); }}
i.pos {{ background: {POS}; }} i.neg {{ background: {NEG}; }} i.neu {{ background: {NEU}; }}
.legend {{ font-size: 0.75rem; color: var(--muted); margin: 8px 0 0; }}
.legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin: 0 3px 0 8px; vertical-align: -1px; }}
.legend i:first-child {{ margin-left: 0; }}
/* Diverging: one row per source, bar from the centre line. */
.div {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 28px; align-items: start; }}
.div .dc:only-child {{ grid-column: 1 / -1; }}
.div .dg {{ color: var(--muted); font-size: 0.72rem; text-transform: uppercase; letter-spacing: .05em; margin: 10px 0 2px; }}
.div .dr {{ display: grid; grid-template-columns: minmax(120px, 42%) 1fr 26px; gap: 8px; align-items: center; font-size: 0.8rem; margin: 2px 0; }}
.div .dn {{ display: flex; align-items: center; min-width: 0; color: var(--ink-2); }}
.div .dn > span {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.div .track {{ position: relative; height: 10px; }}
.div .track::before {{ content: ""; position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: var(--muted); }}
.div .track i {{ position: absolute; top: 0; height: 100%; border-radius: 2px; }}
.div .track i.dot {{ width: 8px; height: 8px; top: 1px; margin-left: -4px; border-radius: 50%; }}
.div .track i.hollow {{ background: transparent !important; border: 1.5px solid currentColor;
  box-sizing: border-box; }}
.div .track i.pos.hollow {{ color: {POS}; }}
.div .track i.neg.hollow {{ color: {NEG}; }}
.div .track i.neu.hollow {{ color: var(--muted); }}
em.hl {{ font-style: normal; font-size: 0.66rem; color: var(--muted); border: 1px solid var(--line);
  border-radius: 3px; padding: 0 4px; margin-left: 6px; white-space: nowrap; flex: none; }}
i.hk {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  border: 1.5px solid var(--muted); vertical-align: -1px; }}
.div .dv {{ text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }}
.div .axis .track {{ height: 14px; }}
.div .axis .track::before {{ display: none; }}
.div .axis b {{ position: absolute; font-weight: 400; font-size: 0.68rem; color: var(--muted); }}
.div .axis b[style*="50%"] {{ transform: translateX(-50%); }}
/* Heatmap. */
table.score td.cc {{ color: var(--ink); }}
table.score td small {{ display: block; font-size: 0.68rem; color: var(--ink-2); margin-top: 2px; }}
table.score td .none {{ color: var(--muted); }}
details.sect > summary {{ cursor: pointer; color: var(--muted); }}
details.sect > summary h2 {{ display: inline; }}
details.sect[open] > summary {{ margin-bottom: 6px; }}
details.sect > summary:focus-visible {{ outline: 2px solid var(--ticker); outline-offset: 3px; }}
details.fold {{ border-top: 1px solid var(--line); padding: 6px 0; }}
details.fold summary {{ cursor: pointer; color: var(--ink); font-size: 0.9rem; }}
footer {{ font-size: 0.78rem; color: var(--muted); margin-top: 18px; }}
footer a {{ color: var(--ink-2); }}
/* Print and Export PDF: light paper colours, coloured marks kept, no navigation, every
   fold open, no row or camp box split across a page. */
@media print {{
  @page {{ margin: 12mm; }}
  :root {{ --page: #fff; --surface: #fff; --ink: #111; --ink-2: #333; --muted: #666;
    --line: #ccc; --wash: rgba(0,0,0,0.04); }}
  html, body {{ background: #fff; }}
  body {{ padding: 0; }}
  main {{ max-width: none; }}
  * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .navs, nav.jump, div.weeks, button.pdf, .asof a.mail,
  details > summary::marker {{ display: none; }}
  .camp, .tile, tr, .div .dr {{ break-inside: avoid; }}
  h2, h3 {{ break-after: avoid; }}
  .tw {{ overflow: visible; }}
  a {{ color: inherit; }}
}}
/* One column of sources: the first column's scale goes, the last one's serves the lot. */
@media (max-width: 700px) {{
  .div {{ grid-template-columns: minmax(0, 1fr); }}
  .div .dc:not(:last-child) .axis {{ display: none; }}
}}
@media (max-width: 600px) {{
  .two {{ grid-template-columns: minmax(0, 1fr); }}
  nav.jump {{ flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }}
  nav.jump::-webkit-scrollbar {{ display: none; }}
  nav.jump a.yr {{ margin-left: 0; }}
  .camps {{ columns: 1; }}
  /* Tables stack: each row a card, each cell its column's name then its value, so no
     column is pushed off the side of a phone. */
  .tw thead {{ display: none; }}
  .tw table, .tw tbody, .tw tr, .tw td {{ display: block; width: auto; }}
  .tw tr {{ border-bottom: 1px solid var(--line); padding: 8px 0; }}
  .tw td {{ border: 0; padding: 2px 0; }}
  .tw td[data-l]:not(.k)::before {{ content: attr(data-l); display: block; font-size: 0.68rem;
    color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
  .tw td:empty {{ display: none; }}
  table.score td.cc[data-l]::before {{ color: var(--ink-2); font-weight: 600; }}
  /* The four camp cells sit two to a line, so an asset takes half the height. */
  table.score td.cc {{ display: inline-block; width: calc(50% - 4px); box-sizing: border-box;
    vertical-align: top; padding: 4px 6px; border-radius: 4px; margin: 2px 1px; }}
}}
"""
