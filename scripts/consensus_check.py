"""Check a week's consensus snapshot before it goes into a pull request.

The page renders whatever the file says, so this is the gate the weekly job runs on
consensus/<week>.json before committing (and CI runs on every committed week, through
tests/test_consensus_check.py). It fails on what would break the page or the site's
rules, and warns on what usually means a scoring slip:

Errors (exit 1)
- not loadable, schema is not 1, `week` differs from the file name, no `bottom_line`
- a stance row without source/group/asset, a stance that is not an integer -2..+2,
  a camp outside the five, the same source scored twice on one asset
- a table whose rows are not as wide as its columns
- HTML in any text (the page escapes it, so it would show as tags), or a claude.ai link
  (private: the repo and the site are public)
- a scoreboard camp cell whose written call points the other way from that camp's
  average score (written "bullish" over a mean of -0.5 or lower, or the reverse): the
  page tints the cell by the mean, so the words and the colour would disagree
- a scoreboard agreement level (High / Medium / Low) that is not the one the stance rows
  give, on an asset with five or more sources
- malformed `beside` tiles or `source_links`
- an `ags` section the page cannot draw or dated after the week, or a grain analyst in the
  stance rows (she sits beside the score)
- a `stories` entry without id/title/theme/mood/voices/of, an id that is not a slug or is
  listed twice, a theme or mood the year page does not know, `voices` outside 1..`of`,
  an id that is not in config/consensus_stories.toml, or a theme that differs from it
- the page does not render

Warnings
- a source that is not in the source list (new voice? add it to the TOML)
- a stance row that still carries the retired `fade` key
- a written "neutral" camp cell over a mean of ±1.25 or more
- a consensus call on the opposite side of the agreement chart's majority
- a scored asset with no scoreboard row, High or Medium agreement written on fewer than
  five sources, a week with no `beside` tiles
- no `stories` at all, more than ten, or a story told by fewer than three voices
- a week that is not a Sunday (weeks before 2026-12-20 ended on Wednesday), an empty camp, fewer than 30 sources scored

A midweek check (consensus/midweek/<date>.json) gets its own, shorter gate: it must
follow a published week by one to six days, carry a summary, name only assets that week
scored, and quote Sunday's call correctly in each `was`.

The year-ahead outlook (consensus/outlook/<year>.json) has its own gate too: known metrics,
kinds and horizons, real dates none of them after `updated`, https links, no call listed
twice. It warns about levels more than a week older than the file and calls too old to
count. It cannot see a row that was deleted: the ledger is append-only by rule.

Usage, from the repo root:

    PYTHONPATH=src .venv/bin/python scripts/consensus_check.py consensus/2026-12-23.json
    PYTHONPATH=src .venv/bin/python scripts/consensus_check.py consensus/outlook/2027.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 (CI's oldest): pytest's own dependency
    import tomli as tomllib

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "config" / "consensus_sources.toml"
STORIES = REPO / "config" / "consensus_stories.toml"
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_STORIES, MIN_STORY_VOICES = 10, 3
CAMPS = ("Mainstream media", "Newsletters", "YouTube", "TV and podcasts", "Retail social")
HTML_RE = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
MIN_SOURCES = 30
#: Other spellings of an asset that have crept into the write-up, and the name the scores
#: use. One name per thing, so "US stocks" is not read as something other than US equities.
ASSET_ALIASES = {"US stocks": "US equities", "AI and semis": "AI / semis",
                 "Oil / energy": "Oil"}
#: Longest cell in the drivers and herd trader tables: about a dozen words, so the two
#: landing tables can be scanned. Detail belongs in the Details folds.
MAX_CELL = 90
#: Weeks end on Sunday from this date (Matt, 2026-12-16); earlier weeks ended Wednesday.
SUNDAY_WEEKS_FROM = dt.date(2026, 12, 20)
#: The first week the Ags section is expected in; it was added to the week before by hand.
AGS_FROM = dt.date(2026, 12, 27)


def written_side(text) -> int | None:
    """+1, -1, 0 for a written call, None when it says neither (Split, Hawkish, blank)."""
    t = re.sub(r"[^\w\s/()-]", " ", str(text)).lower().strip()
    if not t or "split" in t or "mixed" in t:
        return None
    first = re.split(r"[;,(]", t)[0]
    bull = re.search(r"\b(bullish|buy|long|overweight)\b", first)
    bear = re.search(r"\b(bearish|sell|short|underweight)\b", first)
    if bull and not bear:
        return 1
    if bear and not bull:
        return -1
    if re.search(r"\bneutral\b", first):
        return 0
    return None


def _strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")


def _tables(obj, path=""):
    if isinstance(obj, dict):
        if isinstance(obj.get("columns"), list) and isinstance(obj.get("rows"), list):
            yield path, obj
        for k, v in obj.items():
            yield from _tables(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _tables(v, f"{path}[{i}]")


def registry() -> dict[str, dict]:
    return {v["name"]: v for v in tomllib.loads(SOURCES.read_text(encoding="utf-8"))["voice"]}


def ag_names() -> set[str]:
    """Who the Ags section is read from (`[[ags]]`); none of them is a scored voice."""
    return {s["name"] for s in tomllib.loads(SOURCES.read_text(encoding="utf-8")).get("ags", [])}


def story_registry() -> dict[str, dict]:
    return {v["id"]: v for v in tomllib.loads(STORIES.read_text(encoding="utf-8"))["story"]}


def check_stories(doc, known) -> tuple[list[str], list[str]]:
    """The `stories` list: the year page joins weeks by id, so ids are the strict part."""
    import consensus_timeline as tl
    errors, warnings = [], []
    stories = doc.get("stories")
    if stories is None:
        return [], ["no `stories`: the year page will show nothing for this week"]
    if not isinstance(stories, list):
        return ["stories must be a list"], []
    seen = set()
    for i, s in enumerate(stories):
        where = f"stories[{i}] ({s.get('id') if isinstance(s, dict) else s!r})"
        if not isinstance(s, dict) or not all(
                s.get(k) for k in ("id", "title", "theme", "mood", "voices", "of")):
            errors.append(f"{where}: needs id, title, theme, mood, voices and of")
            continue
        sid = s["id"]
        if not SLUG_RE.match(str(sid)):
            errors.append(f"{where}: id must be a lower-case slug like hawkish-fed")
        if sid in seen:
            errors.append(f"{where}: listed twice")
        seen.add(sid)
        if s["theme"] not in tl.THEME_ORDER:
            errors.append(f"{where}: theme {s['theme']!r} is not one of "
                          f"{', '.join(tl.THEME_ORDER)}")
        if s["mood"] not in tl.MOODS:
            errors.append(f"{where}: mood {s['mood']!r} is not one of {', '.join(tl.MOODS)}")
        v, of = s["voices"], s["of"]
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (v, of)) \
                or not 1 <= v <= of:
            errors.append(f"{where}: voices {v!r} of {of!r} must be integers, 1 to of")
        elif v < MIN_STORY_VOICES:
            warnings.append(f"{where}: told by only {v} voices; is it a story yet?")
        reg = known.get(sid)
        if reg is None:
            errors.append(f"{where}: id is not in config/consensus_stories.toml (reuse an "
                          "existing id if it is the same story, else add it there)")
        elif reg.get("theme") != s["theme"]:
            errors.append(f"{where}: theme {s['theme']!r} but the story list says "
                          f"{reg.get('theme')!r}")
    if len(stories) > MAX_STORIES:
        warnings.append(f"{len(stories)} stories; keep the week to {MAX_STORIES} or fewer")
    return errors, warnings


def check_ags(doc) -> tuple[list[str], list[str]]:
    """The `ags` section: grain markets beside the score. The fund numbers must be numbers
    the page can draw, nothing may be dated after the week, and nobody read for this
    section is ever a stance row."""
    errors, warnings = [], []
    ags = doc.get("ags")
    known = ag_names()
    crops = ags.get("crops") if isinstance(ags, dict) else None
    people = {x["name"] for c in (crops if isinstance(crops, list) else [])
              if isinstance(c, dict) and isinstance(c.get("analysts"), list)
              for x in c["analysts"] if isinstance(x, dict) and isinstance(x.get("name"), str)}
    for name in sorted({str(r.get("source")) for r in doc.get("stances", [])} & (known | people)):
        errors.append(f"stances: {name} belongs in `ags`, beside the score, not in it")
    try:
        week = dt.date.fromisoformat(str(doc.get("week")))
    except ValueError:
        return errors, warnings   # reported with the file name
    if ags is None:
        if week >= AGS_FROM:
            warnings.append("no `ags` section (USDA, fund positioning, grain analysts)")
        return errors, warnings
    if not isinstance(ags, dict) or not isinstance(ags.get("usda"), dict) \
            or not isinstance(ags.get("crops"), list) or not ags["crops"]:
        return errors + ["ags needs usda {date, next}, funds_date, funds_prev and crops"], warnings

    def day(where, value):
        try:
            return dt.date.fromisoformat(str(value))
        except ValueError:
            errors.append(f"ags.{where}: {value!r} is not a date")
            return None

    report, funds, prev = (day("usda.date", ags["usda"].get("date")),
                           day("funds_date", ags.get("funds_date")),
                           day("funds_prev", ags.get("funds_prev")))
    due = day("usda.next", ags["usda"]["next"]) if ags["usda"].get("next") else None
    for where, d in (("usda.date", report), ("funds_date", funds)):
        if d and d > week:
            errors.append(f"ags.{where}: {d} is after the week")
    if funds and prev and not 5 <= (funds - prev).days <= 16:
        errors.append(f"ags: funds_prev {prev} is not the weekly report before {funds}")
    if funds and (week - funds).days > 7:
        warnings.append(f"ags: fund positions are from {funds}; is there a newer CFTC report?")
    if due and due <= week:
        warnings.append(f"ags: USDA's {due} report is out; the section still shows {report}")
    for i, c in enumerate(ags["crops"]):
        where = f"ags.crops[{i}] ({c.get('crop') if isinstance(c, dict) else c!r})"
        if not isinstance(c, dict) or not all(
                str(c.get(k) or "").strip() for k in ("crop", "usda")) \
                or not isinstance(c.get("analysts"), list):
            errors.append(f"{where}: needs crop, usda, funds and an analysts list")
            continue
        for x in c["analysts"]:
            if not isinstance(x, dict) or x.get("lean") not in ("bullish", "neutral", "bearish") \
                    or not all(isinstance(x.get(k), str) and x[k].strip() for k in ("name", "view")):
                errors.append(f"{where}: {x!r} must be {{name, lean, view}}, lean one of "
                              "bullish, neutral, bearish")
            elif not {x["name"], x.get("show")} & known:
                errors.append(f"{where}: neither {x['name']} nor their show is an [[ags]] "
                              "source in config/consensus_sources.toml")
        names = [x.get("name") for x in c["analysts"] if isinstance(x, dict)]
        if len(names) != len(set(map(str, names))):
            errors.append(f"{where}: an analyst is listed twice")
        f = c.get("funds")
        if not isinstance(f, dict) or not all(
                isinstance(f.get(k), int) and not isinstance(f.get(k), bool)
                for k in ("net", "change", "low", "high")):
            errors.append(f"{where}: funds needs whole numbers net, change, low and high")
        elif not f["low"] <= f["net"] <= f["high"]:
            errors.append(f"{where}: net {f['net']} is outside its own range, "
                          f"{f['low']} to {f['high']}")
    for x in ags.get("links", []):
        if not (isinstance(x, dict) and x.get("label")
                and str(x.get("url", "")).startswith("https://")):
            errors.append(f"ags.links: {x!r} must be {{label, url}} with an https url")
    return errors, warnings


def check(path: Path, voices: dict | None = None,
          stories: dict | None = None) -> tuple[list[str], list[str]]:
    """(errors, warnings) for one week's file."""
    errors, warnings = [], []
    voices = registry() if voices is None else voices
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"cannot load {path}: {e}"], []
    if doc.get("schema") != 1:
        errors.append(f"schema is {doc.get('schema')!r}, not 1")
    if doc.get("week") != path.stem:
        errors.append(f"week {doc.get('week')!r} differs from the file name {path.stem}")
    else:
        try:
            d = dt.date.fromisoformat(path.stem)
            if d >= SUNDAY_WEEKS_FROM and d.weekday() != 6:
                warnings.append(f"{path.stem} is not a Sunday")
        except ValueError:
            errors.append(f"{path.stem} is not a date")
    if not str(doc.get("bottom_line", "")).strip():
        errors.append("no bottom_line")

    # stance rows
    stances = doc.get("stances", [])
    seen = set()
    for i, r in enumerate(stances):
        where = f"stances[{i}] ({r.get('source')}, {r.get('asset')})"
        if not all(r.get(k) for k in ("source", "group", "asset")):
            errors.append(f"{where}: needs source, group and asset")
            continue
        s = r.get("stance")
        if not isinstance(s, int) or isinstance(s, bool) or not -2 <= s <= 2:
            errors.append(f"{where}: stance {s!r} is not an integer from -2 to +2")
        if r["group"] not in CAMPS:
            errors.append(f"{where}: camp {r['group']!r} is not one of {', '.join(CAMPS)}")
        key = (r["source"], r["asset"])
        if key in seen:
            errors.append(f"{where}: scored twice on the same asset")
        seen.add(key)
        v = voices.get(r["source"])
        if v is None:
            warnings.append(f"{where}: source not in config/consensus_sources.toml")
        if r.get("basis") not in (None, "headlines"):
            errors.append(f"{where}: basis must be 'headlines' or left out, "
                          f"got {r.get('basis')!r}")
        if "fade" in r:
            warnings.append(f"{where}: drop the old 'fade' key; the callout voices are scored "
                            "like any other source")
    used = {r.get("group") for r in stances}
    for c in CAMPS:
        if c not in used:
            warnings.append(f"no stance rows for {c}")
    n_src = len({r.get("source") for r in stances})
    if n_src < MIN_SOURCES:
        warnings.append(f"only {n_src} sources scored (a full week is 35 or more)")

    # tables and text
    for where, t in _tables(doc):
        width = len(t["columns"])
        for j, row in enumerate(t["rows"]):
            if not isinstance(row, list) or len(row) != width:
                errors.append(f"{where}.rows[{j}]: {len(row) if isinstance(row, list) else '?'} "
                              f"cells for {width} columns")
    for where, s in _strings(doc):
        if HTML_RE.search(s):
            errors.append(f"{where}: HTML in text ({HTML_RE.search(s).group(0)})")
        if "claude.ai" in s:
            errors.append(f"{where}: private claude.ai link in a public file")

    # one name per thing, and table cells short enough to scan
    whole = json.dumps(doc, ensure_ascii=False)
    for alias, name in ASSET_ALIASES.items():
        if alias in whole:
            warnings.append(f'"{alias}" should be written "{name}", the asset\'s name in '
                            "the scores, so a reader does not take them for two things")
    for key in ("drivers", "herd_trader"):
        for row in ((doc.get(key) or {}).get("table") or {}).get("rows", []):
            for c in row:
                if len(str(c)) > MAX_CELL:
                    warnings.append(f"{key}: a table cell runs to {len(str(c))} characters "
                                    f"(keep it under {MAX_CELL}): {str(c)[:40]!r}…")

    # the herd trader's Conviction column is computed on the page; keep the file in step
    herd = (doc.get("herd_trader") or {}).get("table") or {}
    if "Conviction" in (herd.get("columns") or []) and "Position" in herd["columns"]:
        sys.path.insert(0, str(REPO / "src"))
        import consensus_page as page
        filled, _ = page.herd_conviction(herd, doc.get("stances"))
        ci, pi = herd["columns"].index("Conviction"), herd["columns"].index("Position")
        for was, now in zip(herd.get("rows") or [], filled["rows"]):
            if ci < len(was) and was[ci] != now[ci]:
                warnings.append(f"herd_trader {was[pi]!r}: conviction written {was[ci]!r} but the "
                                f"scores make it {now[ci]!r} (the page shows {now[ci]!r})")

    # the scoreboard's words against the scores
    sb = doc.get("scoreboard")
    if isinstance(sb, dict) and sb.get("row_assets") and sb.get("camp_groups"):
        cells = {}
        for r in stances:
            cells.setdefault((r.get("asset"), r.get("group")), []).append(r.get("stance", 0))
        cols = sb["columns"]
        majority = {}
        for r in stances:
            m = majority.setdefault(r.get("asset"), [0, 0, 0])
            s = r.get("stance", 0)
            m[0 if s > 0 else 1 if s == 0 else 2] += 1
        for row, asset in zip(sb["rows"], sb["row_assets"]):
            if not asset:
                continue
            for i, col in enumerate(cols):
                camp = sb["camp_groups"].get(col)
                if not camp or i >= len(row):
                    continue
                vals = cells.get((asset, camp))
                side = written_side(row[i])
                if not vals or side is None:
                    continue
                mean = sum(vals) / len(vals)
                if (side > 0 and mean <= -0.5) or (side < 0 and mean >= 0.5):
                    errors.append(f"scoreboard {asset} / {col}: written {row[i]!r} but the "
                                  f"camp's mean is {mean:+.1f} over {len(vals)} sources")
                elif side == 0 and abs(mean) >= 1.25:
                    warnings.append(f"scoreboard {asset} / {col}: written {row[i]!r} but the "
                                    f"camp's mean is {mean:+.1f}")
            if "Agreement" in cols and asset in majority:
                n = sum(majority[asset])
                share = max(majority[asset]) / n
                want = "High" if share >= 0.70 else "Medium" if share >= 0.55 else "Low"
                got = str(row[cols.index("Agreement")]).strip()
                if n >= 5 and got in ("High", "Medium", "Low") and got != want:
                    errors.append(f"scoreboard {asset}: agreement written {got!r} but "
                                  f"{round(100 * share)}% of {n} sources is {want}")
                if n < 5 and got in ("High", "Medium"):
                    warnings.append(f"scoreboard {asset}: agreement {got!r} on only {n} "
                                    "sources; write it as thin")
            if "Consensus call" in cols and asset in majority:
                side = written_side(row[cols.index("Consensus call")])
                bull, _, bear = majority[asset]
                if side and ((side > 0 and bear > bull) or (side < 0 and bull > bear)):
                    warnings.append(f"scoreboard {asset}: consensus call "
                                    f"{row[cols.index('Consensus call')]!r} but the rows are "
                                    f"{bull} bullish to {bear} bearish")

    # every scored asset is written up, and the side-by-side tiles are well formed
    if isinstance(sb, dict) and sb.get("row_assets"):
        for asset in sorted({r.get("asset") for r in stances} - set(sb["row_assets"])):
            warnings.append(f"scoreboard: {asset} is scored but has no written row")
    beside = doc.get("beside")
    if beside is not None:
        tiles = beside.get("tiles") if isinstance(beside, dict) else None
        if not isinstance(tiles, list) or not all(
                isinstance(t, dict) and t.get("name") and t.get("read") for t in tiles):
            errors.append("beside.tiles must be a list of {name, read, note}")
        else:
            for t in tiles:
                link = t.get("link")
                if link is not None and not (isinstance(link, dict) and link.get("label") and
                                             str(link.get("url", "")).startswith("https://")):
                    errors.append(f"beside tile {t['name']!r}: link must be {{label, url}} "
                                  "with an https url")
            survey = [t["name"] for t in tiles if re.search(r"AAII|NAAIM", t["name"])]
            if len(survey) > 1 or any(re.search(r"\d", str(t.get("note", "")))
                                      for t in tiles if t["name"] in survey):
                warnings.append("AAII and NAAIM go in ONE tile, in words, with a link to the "
                                "surveys monitor: the numbers live on sentiment.bluemagicai.com")
    elif stances:
        warnings.append("no `beside` tiles (retail surveys, Wall Street targets)")
    links = doc.get("source_links")
    if links is not None and not (isinstance(links, dict) and all(
            isinstance(u, str) and u.startswith("https://") for u in links.values())):
        errors.append("source_links must map source names to https URLs")

    e, w = check_ags(doc)
    errors += e
    warnings += w

    e, w = check_stories(doc, story_registry() if stories is None else stories)
    errors += e
    warnings += w

    # it renders
    if not errors:
        try:
            import consensus_page as cp
            cp.render(doc, [path.stem])
            import consensus_timeline as tl
            tl.render(tl.build([doc]), int(path.stem[:4]))
        except Exception as e:  # noqa: BLE001 - any render failure blocks the PR
            errors.append(f"render failed: {type(e).__name__}: {e}")
    return errors, warnings


def _direction(text) -> str:
    low = str(text).lower()
    if "split" in low or "neutral" in low or "mixed" in low:
        return "none"
    return "bull" if "bull" in low else "bear" if "bear" in low else "none"


def check_midweek(path: Path) -> tuple[list[str], list[str]]:
    """(errors, warnings) for a midweek check, consensus/midweek/<date>.json: a partial
    read between two Sundays that flags the calls that have moved. It must point at a
    published week, name only assets that week scored, and say what Sunday said."""
    errors, warnings = [], []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"cannot load {path}: {e}"], []
    if doc.get("schema") != 1:
        errors.append(f"schema is {doc.get('schema')!r}, not 1")
    if doc.get("date") != path.stem:
        errors.append(f"date {doc.get('date')!r} differs from the file name {path.stem}")
    for where, s in _strings(doc):
        if HTML_RE.search(s):
            errors.append(f"{where}: HTML in text")
        if "claude.ai" in s:
            errors.append(f"{where}: private claude.ai link in a public file")
    if not str(doc.get("summary", "")).strip():
        errors.append("no summary")
    changes = doc.get("changes")
    if not isinstance(changes, list):
        errors.append("changes must be a list (empty when nothing moved)")
        changes = []
    week_path = path.parent.parent / f"{doc.get('since')}.json"
    sunday = None
    try:
        gap = (dt.date.fromisoformat(path.stem) - dt.date.fromisoformat(str(doc.get("since")))).days
        if not 1 <= gap <= 6:
            errors.append(f"date is {gap} days after `since`; a midweek check sits 1 to 6 "
                          "days after the Sunday it follows")
        sunday = json.loads(week_path.read_text(encoding="utf-8"))
    except ValueError:
        errors.append(f"date {path.stem!r} or since {doc.get('since')!r} is not a date")
    except (OSError, json.JSONDecodeError):
        errors.append(f"since {doc.get('since')!r}: no such week file ({week_path.name})")
    if sunday is not None:
        import consensus_page as cp
        agree = {a["asset"]: a for a in cp.agreement(sunday.get("stances", []))}
        seen = set()
        for i, c in enumerate(changes):
            if not isinstance(c, dict) or not all(str(c.get(k, "")).strip()
                                                  for k in ("asset", "was", "now", "why")):
                errors.append(f"changes[{i}] needs asset, was, now and why")
                continue
            asset = c["asset"]
            if asset in seen:
                errors.append(f"changes: {asset} is listed twice")
            seen.add(asset)
            if asset not in agree:
                errors.append(f"changes: {asset} was not scored in the week of {doc['since']}")
                continue
            a = agree[asset]
            want = {"Bullish": "bull", "Bearish": "bear"}.get(a["majority"], "none")
            if _direction(c["was"]) != want:
                errors.append(f"changes {asset}: `was` says {c['was']!r} but Sunday's call "
                              f"was {a['label']!r}")
            if _direction(c["now"]) == _direction(c["was"]):
                warnings.append(f"changes {asset}: {c['was']!r} to {c['now']!r} is not a "
                                "change of direction; it belongs in `holding`")
            if len(str(c["why"])) > MAX_CELL:
                warnings.append(f"changes {asset}: `why` runs to {len(str(c['why']))} "
                                f"characters (keep it under {MAX_CELL})")
        whole = json.dumps(doc, ensure_ascii=False)
        for alias, name in ASSET_ALIASES.items():
            if alias in whole:
                warnings.append(f'"{alias}" should be written "{name}"')
        if not doc.get("read") or not doc.get("of"):
            warnings.append("no `read` / `of`: the card cannot say how many voices it rests on")
        if not errors:
            try:
                cp.render(sunday, [sunday["week"]], midweek=doc)
            except Exception as e:  # noqa: BLE001 - any render failure blocks the PR
                errors.append(f"render failed: {type(e).__name__}: {e}")
    return errors, warnings


def _outlook_cot(c, doc, warnings):
    """The dollar index positioning on a signs row: copied from the gather's outlook.md."""
    where = "signals cot"
    nums = [c.get(k) for k in ("net", "low", "high", "pct")]
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in nums):
        return [f"{where}: net, low, high and pct must be whole numbers"]
    try:
        d, updated = dt.date.fromisoformat(c["date"]), dt.date.fromisoformat(doc["updated"])
    except (KeyError, TypeError, ValueError):
        return [f"{where}: date must be YYYY-MM-DD"]
    errors = []
    if not c["low"] <= c["net"] <= c["high"] or not 0 <= c["pct"] <= 100:
        errors.append(f"{where}: net must sit between low and high, and pct in 0-100")
    if d > updated:
        errors.append(f"{where}: {d} is after `updated`")
    elif (updated - d).days > 12:
        warnings.append(f"{where}: positions are from {d}; is there a newer CFTC report?")
    return errors


def check_outlook(path: Path) -> tuple[list[str], list[str]]:
    """(errors, warnings) for a year-ahead outlook, consensus/outlook/<year>.json."""
    import consensus_outlook as ol
    errors, warnings = [], []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"cannot load {path}: {e}"], []
    if doc.get("schema") != ol.SCHEMA:
        errors.append(f"schema is {doc.get('schema')!r}, not {ol.SCHEMA}")
    if str(doc.get("year")) != path.stem:
        errors.append(f"year {doc.get('year')!r} differs from the file name {path.stem}")
    if not str(doc.get("summary", "")).strip():
        errors.append("no summary")
    for where, s in _strings(doc):
        if HTML_RE.search(s):
            errors.append(f"{where}: HTML in text")
        if "claude.ai" in s:
            errors.append(f"{where}: private claude.ai link in a public file")
        if where.endswith("url") and not s.startswith("https://"):
            errors.append(f"{where}: must be an https url")
    try:
        updated = ol.day(doc["updated"])
    except (KeyError, ValueError):
        return errors + [f"updated {doc.get('updated')!r} is not a date"], warnings
    metrics = {m["id"]: m for m in doc.get("metrics", [])}
    for source, k in doc.get("kinds", {}).items():
        if k not in ol.KINDS:
            errors.append(f"kinds {source}: {k!r} is not one of {', '.join(ol.KINDS)}")
    for m in metrics.values():
        if m.get("now") is not None and (updated - ol.day(m["now_date"])).days > 7:
            warnings.append(f"{m['name']}: today's level is from {m['now_date']}")

    def dates(where, r):
        for key in ("date", "confirmed"):
            if key == "confirmed" and key not in r:
                continue
            try:
                # A month alone ("2026-12") stands for its last day, which may be ahead.
                ahead = (str(r[key]) > doc["updated"][:len(str(r[key]))])
                ol.day(r[key])
            except (KeyError, ValueError):
                errors.append(f"{where}: {key} {r.get(key)!r} is not a date")
                continue
            if ahead:
                errors.append(f"{where}: {key} {r[key]} is after `updated`")

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    seen = set()
    for i, c in enumerate(doc.get("calls", [])):
        where = f"calls[{i}] ({c.get('source')}, {c.get('metric')})"
        if c.get("metric") not in metrics or not c.get("source") or not c.get("url"):
            errors.append(f"{where}: needs a known metric, a source and a url")
        if not number(c.get("value")):
            errors.append(f"{where}: value {c.get('value')!r} is not a number")
        elif (c.get("low") is None) != (c.get("high") is None) or (
                c.get("low") is not None and not c["low"] <= c["value"] <= c["high"]):
            errors.append(f"{where}: low and high go together, around value")
        if c.get("basis", "year-end") not in ol.BASES:
            errors.append(f"{where}: basis {c['basis']!r} is not one of {', '.join(ol.BASES)}")
        dates(where, c)
        key = (c.get("metric"), c.get("source"), c.get("date"))
        if key in seen:
            errors.append(f"{where}: listed twice on {c.get('date')}")
        seen.add(key)
    for i, r in enumerate(doc.get("reads", [])):
        where = f"reads[{i}] ({r.get('source')}, {r.get('topic')})"
        if not all(r.get(k) for k in ("topic", "source", "lean", "view", "url")):
            errors.append(f"{where}: needs topic, source, lean, view and url")
        dates(where, r)
    for r in (doc.get("signals") or {}).get("rows", []):
        if r.get("status") not in ol.STATUS:
            errors.append(f"signals {r.get('sign')!r}: status must be one of "
                          f"{', '.join(ol.STATUS)}")
        if r.get("cot"):
            errors += _outlook_cot(r["cot"], doc, warnings)
    if not errors:
        for m in metrics.values():
            old = [c["source"] for c in ol.current(doc, m) if c["stale"]]
            if old:
                warnings.append(f"{m['name']}: too old to count, look for a newer one or "
                                f"confirm: {', '.join(old)}")
        try:
            ol.render(doc, nav="", base_css="")
        except Exception as e:  # noqa: BLE001 - any render failure blocks the PR
            errors.append(f"render failed: {type(e).__name__}: {e}")
    return errors, warnings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args(argv)
    voices = registry()
    bad = 0
    for f in args.files:
        folder = f.resolve().parent.name
        errors, warnings = (check_midweek(f) if folder == "midweek"
                            else check_outlook(f) if folder == "outlook"
                            else check(f, voices))
        for w in warnings:
            print(f"{f.name}: warning: {w}")
        for e in errors:
            print(f"{f.name}: ERROR: {e}")
        print(f"{f.name}: {'FAIL' if errors else 'ok'} ({len(errors)} errors, {len(warnings)} warnings)")
        bad += bool(errors)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
