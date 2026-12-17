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
the scoreboard's camp tints and counts all come from the file's `stances` rows (one per source and asset,
scored -2 to +2), so the three cannot disagree with each other. Everything else is prose
and tables the weekly job wrote, rendered as given. No plotly. It wears the monitors'
header and colours (`sentiment_static.base_css`, `site_nav`).
"""
from __future__ import annotations

import html
import json
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import consensus_timeline
from components import sentiment_static as ss

#: Where the weekly files live. CONSENSUS_DIR overrides it (tests, a hand preview).
DEFAULT_DIR = Path(__file__).resolve().parent.parent / "consensus"
WEEK_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SCHEMA = 1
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
#: A scoreboard camp cell is tinted only from this many sources; one or two voices show
#: their score but no colour.
TINT_SOURCES = 3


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
            cells.append(f'<td{attr} data-l="{label}">{_e(c)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    note = f'<p class="note">{_e(t["note"])}</p>' if t.get("note") else ""
    return (f'<div class="tw"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>{note}')


def _bullets(items):
    if not items:
        return ""
    return "<ul>" + "".join(f"<li>{_bold_lead(i)}</li>" for i in items) + "</ul>"


def _bold_lead(text):
    """'Label: rest' with the label in bold, when the label is short."""
    text = str(text)
    head, sep, rest = text.partition(":")
    if sep and 0 < len(head) <= 48 and rest.strip():
        return f"<b>{_e(head)}:</b>{_e(rest)}"
    return _e(text)


def _card(title, body, sub=None, cls="", sid=None):
    sub = f'<p class="lede">{_e(sub)}</p>' if sub else ""
    anchor = f' id="{sid}"' if sid else ""
    return f'<section{anchor} class="card {cls}"><h2>{_e(title)}</h2>{sub}{body}</section>'


def _agreement_chart(stances):
    rows = []
    for a in agreement(stances):
        n = a["n"]
        seg = "".join(
            f'<i class="{cls}" style="width:{100 * v / n:.1f}%" title="{label} {v}"></i>'
            for cls, label, v in (("pos", "Bullish", a["bull"]), ("neu", "Neutral", a["neutral"]),
                                  ("neg", "Bearish", a["bear"])) if v)
        maj = {"Bullish": "pos", "Bearish": "neg"}.get(a["majority"], "")
        label = (a["label"] if a["majority"] == "Split"
                 else f'{a["majority"]} {round(100 * a["share"])}%')
        few = " · few sources" if a["thin"] else ""
        rows.append(
            f'<div class="ar{" thin" if a["thin"] else ""}"><span class="an">{_e(a["asset"])}</span>'
            f'<span class="bar">{seg}</span>'
            f'<span class="am {maj}">{_e(label)}</span>'
            f'<span class="ac">{a["bull"]} / {a["neutral"]} / {a["bear"]} of {n}{few}</span></div>')
    legend = ('<p class="legend"><i class="pos"></i>bullish <i class="neu"></i>neutral '
              '<i class="neg"></i>bearish · counts are bull / neutral / bear of the sources '
              'that spoke to the asset this week. Under 55% on one side there is no majority, so the label gives the lean instead; assets '
              f'with fewer than {THIN_SOURCES} sources are greyed and listed last.</p>')
    return '<div class="agree">' + "".join(rows) + "</div>" + legend


def _diverging_chart(stances, asset):
    rows, last = [], None
    thin = 0
    for camp, source, s, weak in source_stances(stances, asset):
        thin += weak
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
    key = (f'<p class="note"><i class="hk"></i> Hollow marks: {thin} of these scores rest on '
           'headlines or titles only, not a full read. They count the same; a 0 there means '
           'the headlines were mixed.</p>' if thin else "")
    return '<div class="div">' + "".join(rows) + axis + "</div>" + key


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
                      f'{a["n"]} scored voices. This is the headline score.'))
    for t in b.get("tiles", []):
        tiles.append((t.get("name", ""), t.get("read", ""), _tone(t.get("read", "")),
                      t.get("note", "")))
    html_ = "".join(
        f'<div class="tile"><div class="tn">{_e(n)}</div>'
        f'<div class="tr {tone}">{_e(r)}</div><div class="tt">{_e(note)}</div></div>'
        for n, r, tone, note in tiles)
    return _card(b.get("title") or "Commentary vs surveys and Wall Street",
                 f'<div class="tiles">{html_}</div>'
                 + (f'<p class="note">{_e(b["note"])}</p>' if b.get("note") else ""),
                 sub=b.get("intro"))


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


def _level(share):
    return "High" if share >= 0.70 else "Medium" if share >= 0.55 else "Low"


def _scoreboard(sb, stances):
    """The scoreboard: the weekly job's written calls, with each camp cell tinted by that
    camp's computed mean stance and showing the source count under the words.

    `sb["row_assets"]` names, per row, the asset in `stances` the row is about (None for a
    row with no scores, such as Fed policy); `sb["camp_groups"]` maps each camp column's
    header to the `group` it averages. An asset scored this week but missing from the
    written rows gets a row of its own, numbers only. Without the two keys the table is
    drawn as written, untinted."""
    cols, rows = sb["columns"], [list(r) for r in sb["rows"]]
    groups = sb.get("camp_groups") or {}
    row_assets = list(sb.get("row_assets") or [None] * len(rows))
    _, camps, cells = camp_means(stances)
    agree = {a["asset"]: a for a in agreement(stances)}
    camp_idx = {i: groups[c] for i, c in enumerate(cols) if c in groups}
    i_call = cols.index("Consensus call") if "Consensus call" in cols else None
    i_agree = cols.index("Agreement") if "Agreement" in cols else None
    for a in agree:  # scored but not written up
        if a not in row_assets:
            a_ = agree[a]
            row = [""] * len(cols)
            row[0] = a
            if i_call is not None:
                row[i_call] = a_["label"]
            if i_agree is not None:
                row[i_agree] = _level(a_["share"])
            if cols[-1] == "Why":
                row[-1] = "Scored only; not in this week's write-up."
            rows.append(row)
            row_assets.append(a)
    head = "".join(f"<th>{_e(c)}</th>" for c in cols)
    body = []
    for row, asset in zip(rows, row_assets):
        tds = []
        for i, c in enumerate(row):
            lab = f' data-l="{_e(cols[i])}"' if i < len(cols) else ""
            if i == 0:
                tds.append(f'<td class="k"{lab}>{_e(c)}</td>')
            elif i in camp_idx:
                cell = cells.get((asset, camp_idx[i])) if asset else None
                style, sub = "", ""
                if cell:
                    mean, n = cell
                    if mean and n >= TINT_SOURCES:
                        style = (f' style="background:'
                                 f'{_rgba(POS if mean > 0 else NEG, min(abs(mean) / 2, 1) * 0.6)}"')
                    score = "0.0" if round(mean, 1) == 0 else f"{mean:+.1f}"
                    sub = f"<small>{score} · {n} src</small>"
                text = _e(c) if c else ("" if cell else '<span class="none">·</span>')
                tds.append(f'<td class="cc"{style}{lab}>{text}{sub}</td>')
            elif i == i_agree and asset in agree:
                tds.append(f'<td{lab}>{_e(c)}<small>{round(100 * agree[asset]["share"])}% of '
                           f'{agree[asset]["n"]}</small></td>')
            else:
                tone = _tone(c) if i == i_call else ""
                tds.append(f'<td{f" class={chr(34)}{tone}{chr(34)}" if tone else ""}{lab}>{_e(c)}</td>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    note = f'<p class="note">{_e(sb["note"])}</p>' if sb.get("note") else ""
    return (f'<div class="tw"><table class="score"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>{note}'
            '<p class="note">Camp cells: the written call, tinted by the camp\'s average '
            'score (−2 to +2, green bullish, red bearish), with the score and source count '
            'under it. No read, or a dot: the camp gave no view that could be scored. '
            'Cells with fewer than '
            f'{TINT_SOURCES} sources are left untinted.</p>')


def _rgba(hex_color, alpha):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha:.2f})"


def _pretty(week):
    d = datetime.strptime(week, "%Y-%m-%d")
    return f"{d:%b} {d.day}, {d:%Y}"


def week_label(week, all_weeks=None):
    """'Week 51 – Dec 16, 2026': the ISO week number of the snapshot's date, then the
    date, whose year tells one year's week 51 from the next."""
    d = datetime.strptime(week, "%Y-%m-%d").date()
    return f"Week {d.isocalendar()[1]} – {_pretty(week)}"


def file_name(week, all_weeks):
    """The week's file on the site: index.html for the newest, week-<date>.html else."""
    return "index.html" if all_weeks and week == all_weeks[0] else f"week-{week}.html"


def _href(week, all_weeks):
    return "./" if file_name(week, all_weeks) == "index.html" else file_name(week, all_weeks)


def _week_nav(week, all_weeks):
    """The history dropdown, newest first."""
    if not all_weeks:
        return ""
    opts = "".join(
        f'<option value="{_href(w, all_weeks)}"{" selected" if w == week else ""}>'
        f'{_e(week_label(w, all_weeks))}</option>' for w in all_weeks)
    links = " · ".join(f'<a href="{_href(w, all_weeks)}">{_e(week_label(w, all_weeks))}</a>'
                       for w in all_weeks)
    return ('<div class="weeks"><label for="week">Snapshot</label>'
            f'<select id="week" onchange="location.href=this.value">{opts}</select>'
            f'<noscript><p>{links}</p></noscript></div>')


def _header(doc):
    period = doc.get("period") or _pretty(doc["week"])
    asof = f"Week of <b>{_e(period)}</b>"
    if doc.get("built_from"):
        asof += f"<br>Built from the {_e(doc['built_from'])}"
    return ('<header class="top"><div>'
            '<div class="eyebrow">Newsletters · mainstream media · YouTube · TV · retail surveys'
            ' · weekly</div>'
            '<h1><span class="tk">Consensus</span> what the herd thinks</h1>'
            f'</div><div class="asof">{asof}</div></header>')


def _headline(stances, focus):
    """The numbers behind the bottom line, in one row: the focus asset first, then every
    other asset with enough sources, each with its majority and how many voices back it."""
    rows = [a for a in agreement(stances) if not a["thin"]]
    rows.sort(key=lambda a: a["asset"] != focus)
    chips = []
    for a in rows:
        tone = {"Bullish": "pos", "Bearish": "neg"}.get(a["majority"], "")
        read = (a["label"] if a["majority"] == "Split"
                else f'{a["majority"]} {round(100 * a["share"])}%')
        chips.append(f'<span class="chip"><span class="ca">{_e(a["asset"])}</span> '
                     f'<b class="{tone}">{_e(read)}</b> <small>of {a["n"]}</small></span>')
    if not chips:
        return ""
    return ('<div class="chips">' + "".join(chips) + '</div><p class="note">Share of scored '
            'voices on the majority side this week. Media and commentators only; surveys and '
            'Wall Street targets are shown further down.</p>')


#: The detail sections under the landing, in page order (Matt's order, Dec 17): id, the
#: label in the jump bar. The landing itself (bottom line, drivers, herd trader) comes first
#: and is not in the bar.
SECTIONS = (("fades", "Favorite fades"), ("agreement", "Agreement"), ("camps", "Camp by camp"),
            ("scoreboard", "Scoreboard"), ("surveys", "Surveys"),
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
        pair = [_card(
            "How much the herd agrees", _agreement_chart(st)
            + (f'<p class="note">{_e(doc["agreement_note"])}</p>'
               if doc.get("agreement_note") else ""),
            sub="Share of sources on the majority side, per asset, from this week's scored "
                "stances.")]
        n = sum(1 for r in st if r["asset"] == focus)
        if n:
            pair.append(_card(f"Where each source stands on {focus}",
                              _diverging_chart(st, focus),
                              sub=f"Each source's stance this week, {n} sources, by camp."))
        out["agreement"] = f'<div class="two" id="agreement">{"".join(pair)}</div>'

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

    if doc.get("scoreboard"):
        out["scoreboard"] = _card(
            "Scoreboard: consensus per asset class", _scoreboard(doc["scoreboard"], st),
            sub="Agreement is the share of sources on the majority side: "
                "High 70% or more, Medium 55 to 70%, Low under 55%.", sid="scoreboard")

    # After the scoreboard: the media read is established first, then the contrast.
    if doc.get("beside"):
        out["surveys"] = _beside(doc["beside"], st, focus).replace(
            "<section ", '<section id="surveys" ', 1)

    if doc.get("numbers") or doc.get("catalysts"):
        pair = ([_card("Key numbers", _table(doc["numbers"]))] if doc.get("numbers") else []) \
            + ([_card("Catalysts ahead", _bullets(doc["catalysts"]))]
               if doc.get("catalysts") else [])
        out["numbers"] = f'<div class="two" id="numbers">{"".join(pair)}</div>'

    if doc.get("details"):
        folds = "".join(f'<details class="fold"><summary>{_e(t["title"])}</summary>'
                        f'{_table(t)}</details>' for t in doc["details"])
        if st:
            folds = _scores_fold(st, doc.get("source_links") or {}) + folds
        out["details"] = _card("Details", folds, sub="Supporting tables. Open a heading.",
                               sid="details")

    if doc.get("coverage"):
        out["coverage"] = _card("Coverage: which voices were read this week",
                                _table(doc["coverage"]), sid="coverage")
    return out


def _jump_bar(present, year_link):
    """The row of section links under the title. It stays pinned while the page scrolls, so
    any section is one tap away; on a phone it is one line that swipes sideways."""
    links = "".join(f'<a href="#{sid}">{_e(label)}</a>' for sid, label in SECTIONS
                    if sid in present)
    year = ('<a class="yr" href="timeline.html">The year in stories &rarr;</a>'
            if year_link else "")
    if not links and not year:
        return ""
    return (f'<nav class="jump" aria-label="Sections"><span>Jump to</span>{links}{year}</nav>')


def render(doc, all_weeks=()):
    """One week's snapshot as a full HTML document: the landing (bottom line, what is
    driving the story, the herd as one trader), then the detail sections in `SECTIONS`
    order, with a pinned bar of links to them under the title."""
    week = doc["week"]
    st = doc.get("stances", [])
    blocks = _sections(doc, st)
    parts = [ss.site_nav(SITE_NAME), _header(doc), _week_nav(week, list(all_weeks)),
             _jump_bar(blocks, bool(all_weeks))]

    parts.append(f'<section class="card bottom"><h2>Bottom line</h2>'
                 f'<p>{_e(doc["bottom_line"])}</p>'
                 f'{_headline(st, doc.get("focus_asset", "US equities"))}</section>')

    if doc.get("drivers"):
        d = doc["drivers"]
        parts.append(_card("What's driving the story", _table(d["table"], tone_cols=(4,)),
                           sub=d.get("intro")))

    if doc.get("herd_trader"):
        h = doc["herd_trader"]
        body = (_table(h["table"], tone_cols=(0,)) + _bullets(h.get("bullets"))
                + (f'<p class="note">{_e(h["note"])}</p>' if h.get("note") else ""))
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
            f'<body><main>{"".join(parts)}</main></body></html>')


def write_site(out_dir):
    """Render every week into `out_dir`. Returns {file name: path}, newest first; empty
    when there are no weeks, so a caller can refuse to publish nothing."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    all_weeks = weeks()
    written = {}
    for week in all_weeks:
        path = out_dir / file_name(week, all_weeks)
        path.write_text(render(load(week), all_weeks), encoding="utf-8", newline="")
        written[path.name] = path
    # The year pages, after the weeks: the stories that lasted (consensus_timeline).
    if all_weeks:
        tl = consensus_timeline.build([load(w) for w in all_weeks])
        for year in tl.years:
            path = out_dir / consensus_timeline.page_name(year, tl.years)
            path.write_text(consensus_timeline.render(
                tl, year, nav=ss.site_nav(SITE_NAME), base_css=ss.base_css() + CSS),
                encoding="utf-8", newline="")
            written[path.name] = path
    return written


CSS = f"""
.card h2 {{ font-size: 1.05rem; font-weight: 600; margin-bottom: 6px; }}
.card .lede {{ font-size: 0.85rem; margin: 0 0 10px; }}
.card.bottom {{ border-left: 3px solid var(--ticker); }}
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
.two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 0 12px; }}
.camps {{ columns: 340px; column-gap: 12px; }}
.camp {{ border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px;
  break-inside: avoid; margin: 0 0 12px; }}
.card.bottom p.note {{ font-size: 0.78rem; color: var(--muted); margin: 8px 0 0; line-height: 1.4; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }}
.chip {{ border: 1px solid var(--line); border-radius: 999px; padding: 3px 10px;
  font-size: 0.8rem; white-space: nowrap; }}
.chip .ca {{ color: var(--ink-2); }}
.chip b {{ color: var(--ink); font-weight: 600; }}
.chip b.pos {{ color: {POS}; }}
.chip b.neg {{ color: {NEG}; }}
.chip small {{ color: var(--muted); }}
.camp h3 {{ color: var(--ink); font-size: 0.92rem; margin: 0 0 4px; }}
.camp .more {{ font-size: 0.82rem; margin: 8px 0 0; }}
.camp .more a {{ color: var(--ticker); text-decoration: none; }}
.lean {{ font-weight: 400; font-size: 0.8rem; color: var(--muted); margin-left: 6px; }}
div.weeks {{ display: flex; align-items: center; gap: 8px; font-size: 13px; margin: -4px 0 12px; }}
div.weeks label {{ color: var(--muted); }}
div.weeks select {{ background: var(--surface); color: var(--ink); border: 1px solid var(--line);
  border-radius: 6px; padding: 4px 8px; font: inherit; }}
div.weeks select:focus-visible {{ outline: 2px solid var(--ticker); outline-offset: 1px; }}
div.weeks noscript p {{ margin: 0; }}
div.weeks a {{ color: var(--ink-2); }}
nav.jump {{ position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 6px;
  align-items: center; padding: 8px 0; margin: 2px 0 10px; background: var(--page);
  border-bottom: 1px solid var(--line); font-size: 0.82rem; }}
nav.jump span {{ color: var(--muted); margin-right: 4px; text-transform: uppercase;
  letter-spacing: .05em; font-size: 0.7rem; }}
nav.jump a {{ color: var(--ink-2); text-decoration: none; border: 1px solid var(--line);
  border-radius: 999px; padding: 3px 11px; white-space: nowrap; }}
nav.jump a:hover, nav.jump a:focus-visible {{ color: var(--ink); border-color: var(--muted); }}
nav.jump a.yr {{ margin-left: auto; border-color: transparent; color: var(--ticker); }}
nav.jump a.yr:hover {{ text-decoration: underline; }}
[id] {{ scroll-margin-top: 56px; }}
html {{ scroll-behavior: smooth; }}
@media (prefers-reduced-motion: reduce) {{ html {{ scroll-behavior: auto; }} }}
h2.divider {{ display: flex; align-items: center; gap: 12px; margin: 26px 0 12px;
  font-size: 0.72rem; font-weight: 600; color: var(--muted); text-transform: uppercase;
  letter-spacing: .08em; }}
h2.divider::before, h2.divider::after {{ content: ""; flex: 1; height: 1px; background: var(--line); }}
/* Agreement: one stacked bar per asset. */
.agree .ar {{ display: grid; grid-template-columns: 120px 1fr 150px; gap: 2px 10px; align-items: center; margin: 7px 0; font-size: 0.85rem; }}
.agree .an {{ color: var(--ink); }}
.agree .ar.thin {{ opacity: 0.55; }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }}
.tile {{ border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; }}
.tile .tn {{ font-size: 0.75rem; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
.tile .tr {{ font-size: 1.15rem; font-weight: 600; color: var(--ink); margin: 4px 0; }}
.tile .tr.pos {{ color: {POS}; }} .tile .tr.neg {{ color: {NEG}; }}
.tile .tt {{ font-size: 0.8rem; color: var(--ink-2); line-height: 1.4; }}
td a {{ color: var(--ink); }}
.agree .bar {{ display: flex; height: 12px; border-radius: 3px; overflow: hidden; background: var(--wash); }}
.agree .bar i {{ display: block; height: 100%; }}
.agree .am {{ font-weight: 600; line-height: 1.2; }}
.agree .ac {{ grid-column: 2 / 4; font-size: 0.72rem; color: var(--muted); margin-top: -3px; }}
i.pos {{ background: {POS}; }} i.neg {{ background: {NEG}; }} i.neu {{ background: {NEU}; }}
.legend {{ font-size: 0.75rem; color: var(--muted); margin: 8px 0 0; }}
.legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin: 0 3px 0 8px; vertical-align: -1px; }}
.legend i:first-child {{ margin-left: 0; }}
/* Diverging: one row per source, bar from the centre line. */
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
details.fold {{ border-top: 1px solid var(--line); padding: 6px 0; }}
details.fold summary {{ cursor: pointer; color: var(--ink); font-size: 0.9rem; }}
footer {{ font-size: 0.78rem; color: var(--muted); margin-top: 18px; }}
footer a {{ color: var(--ink-2); }}
@media (max-width: 600px) {{
  .two {{ grid-template-columns: minmax(0, 1fr); }}
  nav.jump {{ flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }}
  nav.jump::-webkit-scrollbar {{ display: none; }}
  nav.jump a.yr {{ margin-left: 0; }}
  .camps {{ columns: 1; }}
  .agree .ar {{ grid-template-columns: 84px 1fr 104px; }}
  /* Tables stack: each row a card, each cell its column's name then its value, so no
     column is pushed off the side of a phone. */
  .tw thead {{ display: none; }}
  .tw table, .tw tbody, .tw tr, .tw td {{ display: block; width: auto; }}
  .tw tr {{ border-bottom: 1px solid var(--line); padding: 8px 0; }}
  .tw td {{ border: 0; padding: 2px 0; }}
  .tw td[data-l]:not(.k)::before {{ content: attr(data-l); display: block; font-size: 0.68rem;
    color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
  .tw td:empty {{ display: none; }}
  /* The four camp cells sit two to a line, so an asset takes half the height. */
  table.score td.cc {{ display: inline-block; width: calc(50% - 4px); box-sizing: border-box;
    vertical-align: top; padding: 4px 6px; border-radius: 4px; margin: 2px 1px; }}
}}
"""
