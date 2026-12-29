"""The sentiment page as one self-contained HTML file, published at sentiment.bluemagicai.com.

The app's `/sentiment` page stays local-only (`local_pages`): the published copy is this
file, rendered from the same read and the same two figures, and pushed to its own GitHub
Pages repo by dbmf-tracker's `deploy/publish_pages.py --key surveys`, the way the DBMF,
AHLT and ORR monitors are (docs/surveys-publishing.md). Publishing NAAIM's and AAII's history was cleared against
their terms by the operator on 2026-11-09; the app's gate is unchanged, because the
deployed app is not where the publication happens.

What the static page keeps from the app, and how:

- **Both lookbacks.** The 1Y/3Y toggle redrew the charts server-side. Here every
  lookback's figures, summary and notes are embedded, and the toggle swaps them with
  `Plotly.react`; the figures carry the page's `uirevision`, so a zoom survives a flip.
- **The y-axis re-fit on zoom.** The app's own `clientside.js` is inlined and its
  `autoscale_y_axes` is called on every `plotly_relayout`, exactly as the Dash
  clientside callback calls it, so the published page cannot fit its axes by a
  different rule than the app does. It finds the plot as `#<id> .js-plotly-plot`, which
  is why each chart is drawn inside a wrapper carrying the id.
- **Not the PNG export.** It leans on html2canvas and the app's theme container; a
  reader of a static page has the browser's own screenshot.

**Card order.** The current readings lead: under the tiles come the percentiles card
(`percentiles_card`: each survey's newest reading over three histories, since
2026-11-12), then the NAAIM card and the AAII votes and allocation cards (the newest
week and month, their recent rows), which the lookback toggle never changes; NAAIM
first, in the tiles' order (its card since 2026-11-12). The toggle follows, directly
above the two cards it redraws (sentiment against price, weekly columns), and the
allocation-against-price history follows, then the say-against-do chart
(`aaii_say_do`, since 2026-11-26) closes the page. Until 2026-11-10 the columns sat
last, three cards below the toggle that drives them; until 2026-11-12 the votes and
allocation cards sat below the charts. The allocation survey has its own notes
(`aaii_allocation.caption`), outside `#notes`, which the toggle rewrites.

**The readings strip** replaces the app's summary sentence: one tile per survey (its
own number, its index on the lookback, its date) and one for the stocks share, so the
page leads with three numbers rather than a paragraph. Since 2026-11-12 each tile is
built to be read at a glance: its percentile against the full history in a badge at
the top right, a 0-100 gauge under the value, and one line in words ("Near its lows
since 1987"), all in the tier's colour (`sentiment.percentile_tier`: warm toward the
history's highs, cool toward its lows, plain in between), which also edges the tile.
None of that moves with the lookback, so it is drawn once. The toggle rewrites the two
survey tiles' value, crowd-state line (`sentiment.crowd_state`, the index at the
chart's 80 and 20) and date (`#readings [data-key]`); the stocks tile is static.

**The price card's three switches** (since 2026-11-19): "Scale" swaps the range index
for each survey as read (`sentiment.SCALE_RAW`, one more figure in the payload under
`PRICE_RAW_KEY`, embedded once because it does not move with the lookback). "SPY
drawdown shading" drops the bands and their legend keys in the browser (every shape and
trace in a `drawdown` legend group), so no second copy of any figure is embedded for it.
"SPY panel" takes the price panel off: a figure without it has other axes and another
height, so each price figure is embedded a second time without the panel (the
`NO_SPY` suffix on its key).

**Provisional weeks** are not marked anywhere on the page but its footer
(`sentiment.provisional_note`), since 2026-11-12: readers did not use the distinction.

**Card text.** Each card opens on one sentence; the rest sits in a closed
`<details>` ("How to read this").

**On a phone** (below 600px, `fitted` in the page's script) the two weekly charts open
on `sentiment.PHONE_OPEN_YEARS`, not five years, every chart is taller by what the
lifted zoom buttons take, and the price chart by its legend's extra rows as well. The
y axes are then re-fitted to the window on screen, as they are after every lookback
flip: `Plotly.react` restores a reader's zoom on x (the figures' `uirevision`) but
not the y ranges the re-fit set, so a flip after a zoom showed one year of SPY on the
five-year scale (found 2026-11-10). Every draw hands Plotly a copy of the embedded
layout (`fitted`), because Plotly writes the kept zoom into the object it is given and
a figure drawn a second time then broke the zoom tracking (2026-11-19).

The figures are serialized by plotly.py and drawn by the plotly.js release it bundles,
loaded from Plotly's CDN rather than inlined (about 4.6 MB). The version is read from the
installed plotly.py at render time (`plotly_js_url`), never pinned here: the JSON a
plotly.py writes is the format its own bundled plotly.js reads, and the CI resolver and
the publishing venv do not install the same plotly.py.

`generated_at` is written as `"generated_at":"..."` on purpose: publish_pages masks that
exact spelling when deciding whether anything changed, so a rebuild with no new data
pushes nothing.
"""
from __future__ import annotations

import html
import json
from datetime import date, datetime, timezone
from pathlib import Path

import plotly.offline

import viz_constants as vc
from components import (
    aaii_allocation,
    aaii_say_do,
    aaii_votes,
    bofa_card,
    meisler_card,
    naaim_card,
    percentiles_card,
    sentiment,
    stax_card,
)


def plotly_js_url():
    """The CDN build of the plotly.js the installed plotly.py bundles."""
    return f"https://cdn.plot.ly/plotly-{plotly.offline.get_plotlyjs_version()}.min.js"


CLIENTSIDE_JS = Path(__file__).resolve().parent.parent / "assets" / "clientside.js"

#: The page's name, "Investor Sentiment" since 2026-12-21 (Matt): it was "Surveys, NAAIM
#: and AAII" until BofA's survey, Meisler's poll and Schwab's STAX (accounts, not a
#: poll) joined, and listing five sources made the title too long. The sources go in the
#: eyebrow instead.
TITLE = "Investor Sentiment: AAII, NAAIM, BofA FMS, Schwab STAX, Meisler poll"
#: The fund pages' header, in their words: an uppercase eyebrow naming the sources the
#: way theirs name the fund, then the page's name in the accent. The eyebrow names only
#: the sources whose cards are on the page (`eyebrow`).
EYEBROW = "AAII · NAAIM · against SPY"
#: The same with AAII's asset allocation survey on the page: its cards say which AAII
#: survey they are, so the eyebrow stays short enough for one line with every source.
EYEBROW_ALLOCATION = EYEBROW
#: Each later source's eyebrow name, in page order after AAII and NAAIM.
EYEBROW_MORE = (("bofa", "BofA FMS"), ("stax", "Schwab STAX"), ("meisler", "Meisler poll"))
H1_TICKER, H1_REST = "Investor Sentiment", ""
#: The title's ticker word. Not `--accent`: that is the app's button blue, which on
#: this theme is #002b36, and on the #1a1a1a page drew "Surveys" at a contrast of
#: about 1.2 to 1, an invisible word (2026-11-10 page review). The theme's blue reads
#: at 4.8 to 1; tests hold it above 4.5.
TICKER_COLOR = vc.SOLARIZED_DARK_BLUE
#: The page, card and border colours, and the column, of the DBMF, AHLT and ORR pages
#: (dbmf-tracker's templates, dark theme), so moving between the four monitors keeps
#: the background and the header in place. Until 2026-11-12 this page took the app's
#: #1a1a1a and a 1400px column: visibly greyer, and wider, so the Monitors row jumped
#: sideways on every switch. The charts' backgrounds are transparent, so they sit on
#: whatever card colour this sets. Hand-kept in step with those templates, as the
#: Monitors row is.
PAGE_COLOR, SURFACE_COLOR, LINE_COLOR = "#0d1013", "#151a1e", "rgba(255,255,255,0.09)"
PAGE_MAX_WIDTH_PX, PAGE_GUTTER_PX = 1180, 20
#: Their text colours too (the same templates' dark theme): the near-white the titles
#: and values take, the grey of body text and axis labels, and the dimmer grey of
#: eyebrows and footnotes. Until 2026-11-16 the published pages kept the app's own
#: pair, which is Solarized's cream (#fdf6e3 on #eee8d5): beside the fund pages'
#: cool white and grey the text read as yellowed. The app itself keeps its theme;
#: only what is published changes, here and in `page_ink`.
INK, INK_2, MUTED = "#eef2f5", "#b6bfc8", "#7f8993"
#: The tiles' tier tones (`sentiment.percentile_tier`): warm toward a history's highs,
#: cool toward its lows. Neither is a series colour on this page (the votes' green and
#: red, the allocation's bonds blue is darker), so a tile never reads as one of them.
TONE_HIGH, TONE_LOW = "#e3a33b", "#6fb0e0"
DESCRIPTION = ("What investors say and do. NAAIM exposure and AAII bulls minus bears "
               "against SPY, weekly, as range "
               "indexes with SPY's drawdowns behind them, and AAII members' monthly "
               "split between stocks, bonds and cash since 1987.")
HOME = "https://bluemagicai.com/"
#: The header every monitor page carries, in two rows (dbmf-tracker docs/design/
#: trend-summary.md). Row one names the sites, with the trend-following funds folded into
#: ONE entry that points at their summary; row two, drawn only on the trend pages (so never
#: by this app), lists that group's pages. A fund outside the group is its own entry.
#:
#: Hand-kept in step with dbmf-tracker's `dbmf_tracker/sites.py`, which draws the same
#: header on the fund pages and cannot be imported here; its tests/test_site_nav.py pins
#: that side and names this file. `market_internals_static` draws this row with itself
#: current, and the app's own Monitors menu (`app_cot._MONITOR_GROUPS`) follows it.
TREND_GROUP = ("Trend following", "https://trend.bluemagicai.com/")
#: The group's pages, which the app's Monitors menu lists one by one.
TREND = (("DBMF", "https://dbmf.bluemagicai.com/"),
         ("AHLT", "https://ahlt.bluemagicai.com/"),
         ("KMLM", "https://kmlm.bluemagicai.com/"))
#: Row one after the group. Market is the market internals page, a site of its own since
#: 2026-11-11. Consensus is the weekly consensus snapshot (`consensus_page`), since
#: 2026-12-16.
SITES = (("ALLW", "https://allw.bluemagicai.com/"),
         ("ORR", "https://orr.bluemagicai.com/"),
         ("Roundhill", "https://roundhill.bluemagicai.com/"),
         ("Sentiment", "https://sentiment.bluemagicai.com/"),
         ("Market", "https://internals.bluemagicai.com/"),
         ("ETF", "https://etf.bluemagicai.com/"),
         ("Consensus", "https://consensus.bluemagicai.com/"))
#: Hover text per entry, and the entry the divider between the funds and the
#: market-context sites is drawn before.
SITE_TITLES = {"ALLW": "Risk parity", "ORR": "Equity long/short",
               "Roundhill": "Roundhill fund books: DRAM, CHAT, LYTE, HUMN, MARS, MEME",
               "Sentiment": "Investor sentiment: AAII, NAAIM, BofA FMS, Schwab STAX, Meisler poll",
               "Market": "Market internals",
               "ETF": "ETF flows and positioning",
               "Consensus": "What newsletters, media, YouTube and TV think this week"}
CONTEXT_FROM = "Sentiment"
CURRENT = "Sentiment"
#: Entries that carry a small "New" chip in the monitors row and the app's Monitors
#: menu, and the last day they carry it (Matt, 2026-12-18: call out the new Consensus
#: links). A page republishes when its content changes, so the chip leaves with the
#: first rebuild after that day. Hand-kept in step with dbmf-tracker's sites.py.
NEW_UNTIL = {"Consensus": date(2027, 1, 31)}
NEW_CHIP_TITLE = "New monitor"


def is_new(name, today=None):
    """True while `name` (a monitors-row entry) still carries its "New" chip."""
    until = NEW_UNTIL.get(name)
    return until is not None and (today or date.today()) <= until


def new_chip_html(name, today=None):
    """The "New" chip to put inside `name`'s link, or nothing."""
    return '<span class="new">New</span>' if is_new(name, today) else ""
SOURCES = ("Sources: NAAIM Exposure Index (naaim.org), AAII Sentiment Survey (aaii.com), "
           "SPY total return, CFTC Commitments of Traders (S&P 500 consolidated).")
#: The same line with the allocation survey named, for a page that carries its cards.
SOURCES_ALLOCATION = SOURCES.replace(
    "AAII Sentiment Survey (aaii.com)",
    "AAII Sentiment Survey and Asset Allocation Survey (aaii.com)")

#: Zoom buttons left off below 600px, where the full ladder (3M to Max, nine buttons) runs
#: past the plot's left edge and over the panel title. Seven fit, as the page had before
#: 3M and 6M were added; 2Y and 15Y sit between neighbours a phone reader can still pick.
PHONE_HIDDEN_RANGES = ("2Y", "15Y")
PHONE_QUERY = "(max-width: 600px)"
#: How far the zoom buttons rise on a phone, in px, so they sit above the top panel's
#: title rather than over it: the seven left span the plot's width (from 81 of 309 px,
#: where the title ends at 181; measured 2026-11-10 on all three range-button charts).
#: 22 cleared the one-line titles; the columns chart's two-line row header needs 32.
PHONE_BUTTON_LIFT_PX = 32
#: Extra height for the price chart on a phone, px. Its legend wraps from one row to
#: four there and Plotly takes the room out of the plot, which shrank the gap between
#: the panels under the index panel's two-line readout until it sat on SPY's line.
#: Three more rows at about 29px each (measured at 375px, 2026-11-10: with 57 the gap
#: was 27px under a 31px readout; with 90 the plot is 368px and the gap 29).
PHONE_LEGEND_ROOM_PX = 90

PRICE_ID = "price"
#: The as-read price figure's payload key, beside the lookback keys: drawn from the
#: default read and embedded once, since nothing in it follows the lookback.
PRICE_RAW_KEY = "price_raw"
#: Appended to a price figure's key for its copy without the SPY panel.
NO_SPY = "_nospy"
COLUMNS_ID = "columns"
VOTES_ID = "votes"
#: The payload key for the AAII votes figures, beside the lookback keys: the card does
#: not depend on the lookback, so it is embedded once and drawn once. Four blocks
#: (still called halves, the name from when there were two).
VOTES_KEY = "votes"
VOTES_HALVES = ("recent", "history", "spread")
#: The AAII allocation card: the same block grid, its own payload key.
ALLOCATION_ID = "allocation"
ALLOCATION_KEY = "allocation"
ALLOCATION_BLOCKS = ("recent", "history", "gap", "latest")
#: (element id, payload key) of every block-grid card, drawn once each by the same JS.
NAAIM_ID = "naaim"
NAAIM_KEY = "naaim"
NAAIM_BLOCKS = ("recent", "change", "history")
BOFA_ID = "bofa"
BOFA_KEY = "bofa"
BOFA_BLOCKS = ("cash", "stocks", "crowded", "growth", "inflation", "tail")
STAX_ID = "stax"
STAX_KEY = "stax"
STAX_BLOCKS = ("score", "change", "bought", "sold")
MEISLER_ID = "meisler"
MEISLER_KEY = "meisler"
#: Every block the card can hold; `meisler_card.blocks(poll)` is what one page draws
#: (the last two need the S&P 500 index in the store).
MEISLER_BLOCKS = meisler_card.BLOCKS + meisler_card.SCORED_BLOCKS
PERCENTILES_ID = "percentiles"
PERCENTILES_KEY = "percentiles"

GRID_CARDS = ((PERCENTILES_ID, PERCENTILES_KEY), (NAAIM_ID, NAAIM_KEY), (VOTES_ID, VOTES_KEY), (ALLOCATION_ID, ALLOCATION_KEY),
              (BOFA_ID, BOFA_KEY), (STAX_ID, STAX_KEY), (MEISLER_ID, MEISLER_KEY))
#: The AAII allocation against SPY: one figure, not indexed, so embedded once like the
#: grid cards, but drawn and re-fitted on zoom like the price chart.
ALLOCATION_PRICE_ID = "allocation-price"
#: The allocation survey's notes, static beside the sentiment ones.
ALLOCATION_NOTES_ID = "allocation-notes"
#: The readings strip, and the stocks tile's key beside the surveys' own.
READINGS_ID = "readings"
STOCKS_KEY = "stocks"
ALLOCATION_PRICE_KEY = "allocation_price"
#: Say against do (`aaii_say_do`): one figure, drawn once and re-fitted like the
#: allocation chart, closing the page under it.
SAY_DO_ID = "say-do"
SAY_DO_KEY = "say_do"
#: The survey filter (2026-11-26, "is there a good way to filter to just show naaim or
#: aaii"). Every card, tile and percentile block carries `data-survey`; one marked BOTH
#: stays under either of those two. The price chart, the one card that draws both surveys on
#: one panel, drops the other survey's traces instead (by trace name, NAAIM... or
#: AAII...). The weekly columns chart stays whole: each survey is its own panel there,
#: and dropping one would leave an empty panel. The filter rides in the URL hash
#: (#naaim, #aaii), so a filtered view can be linked.
#:
#: BofA and Schwab have a filter each since 2026-12-16 (#bofa, #schwab), and only when
#: their card is on the page. BOTH means NAAIM and AAII, so what carries it (the two
#: weekly charts, their lookback buttons, the notes) hides under these two: neither
#: survey is drawn there. Meisler's poll joined them on 2026-12-21 (#meisler).
BOTH, NAAIM, AAII = "both", "naaim", "aaii"
BOFA, SCHWAB, MEISLER = "bofa", "schwab", "meisler"
FILTER_ID = "survey-filter"
#:
#: The page opens on a summary since 2026-12-21 ("the surveys page is getting busy"):
#: the readings tiles for every survey, the percentiles card, and the one chart that
#: is about the surveys together (sentiment against price) with its lookback buttons.
#: What the summary shows carries `data-summary`, itself or on an ancestor. Each
#: survey's button shows that survey's detail as before, and All (#all) is the long
#: page. No hash is the summary, so an old link without one lands there.
SUMMARY, ALL = "summary", "all"
SURVEY_FILTERS = ((SUMMARY, "Summary"), (NAAIM, "NAAIM"), (AAII, "AAII"), (BOFA, "BofA"),
                  (SCHWAB, "Schwab"), (MEISLER, "Meisler"), (ALL, "All"))
#: The readings tiles' and the percentiles card's blocks, by key.
TILE_SURVEY = {"naaim": NAAIM, "aaii": AAII, STOCKS_KEY: AAII, BOFA: BOFA, SCHWAB: SCHWAB,
               MEISLER: MEISLER}
BLOCK_SURVEY = {"naaim": NAAIM, "votes": AAII, "bulls_bears": AAII}
#: Folded cards are remembered in this viewer's browser only (localStorage), a
#: per-reader convenience; the page renders every card open without it.
FOLD_STORE_KEY = "surveys-folded"
#: The weekly columns chart's panels fold one by one, from their titles (2026-11-26,
#: "make each of the weekly columns panel charts foldable"). One figure, not four: the
#: panels share one x axis, so a zoom or a range button moves all four, and splitting
#: them would lose that. A folded panel keeps its title (the click target) and gives
#: its height back, so the chart shrinks rather than leaving a gap. Remembered per
#: browser like the card folds, as the panels' indexes top to bottom.
PANEL_STORE_KEY = "surveys-folded-panels"


def survey_tiles(read):
    """The readings strip's survey tiles for one lookback: label, value, state, context,
    foot. The value is the survey's own number; the index it sits at is the context,
    led by the crowd state that index means (`sentiment.crowd_state`), then its
    percentile against every official week (`sentiment.latest_percentile`). The
    percentile does not move with the lookback; the tile carries it on every lookback
    so the toggle's redraw rewrites it with the same words."""
    n = read.lookback_years
    return [{"key": r["key"], "label": r["label"], "value": f"{r['value']:.1f}",
             "state": r["state"],
             "context": f"index {r['index']:.0f} of 100 on its {n}-year range",
             "pct": r["pct"], "rank": r["rank"], "foot": _date(r["date"])}
            for r in sentiment.readings(read)]


def stocks_tile(allocation):
    """The stocks share and its gap from the average since the survey began."""
    share = float(allocation.recent.iloc[0]["stocks"])
    gap = share - float(allocation.average["stocks"])
    pct = allocation.latest_pct.get("stocks")
    return {"key": STOCKS_KEY, "label": "AAII stocks allocation", "value": f"{share:.1f}%",
            "context": (f"{abs(gap):.1f} points {'above' if gap >= 0 else 'below'} its "
                        f"average since {allocation.since.year}"),
            "pct": (sentiment.percentile_phrase(pct[1], allocation.since.year)
                    if pct else None),
            "rank": (*pct, allocation.since.year) if pct else None,
            "foot": f"{allocation.last:%b %Y}"}


def _moved(change, unit, since):
    """"up 0.2 points from Nov", or "unchanged from Nov"."""
    if abs(change) < 0.005:
        return f"unchanged from {since:%b}"
    return f"{'up' if change > 0 else 'down'} {abs(change):.2f}".rstrip("0").rstrip(".") \
        + f"{unit} from {since:%b}"


def bofa_tile(fms):
    """Fund managers' average cash, the survey's headline number, against the month
    before, led by where it sits against BofA's own rule lines (the two drawn on the
    card's cash chart). No percentile yet (see `bofa_card`)."""
    cash = fms.frame["cash"].dropna()
    sell, buy = bofa_card.SELL_AT, bofa_card.BUY_AT
    now = float(cash.iloc[-1])
    state = (f"At or under BofA's {sell:g}% sell line" if now <= sell
             else f"At or over BofA's {buy:g}% buy line" if now >= buy
             else f"Between BofA's {sell:g}% sell and {buy:g}% buy lines")
    context = (_moved(float(cash.iloc[-1] - cash.iloc[-2]), " points", cash.index[-2])
               if len(cash) > 1 else "first month on file")
    return {"key": BOFA, "label": "BofA fund manager cash", "value": f"{cash.iloc[-1]:.1f}%",
            "state": state, "context": context, "foot": f"{cash.index[-1]:%b %Y}"}


def stax_tile(stax):
    """Schwab's trading activity score against the month before, led by the range it
    has kept since the file begins. A range, not a percentile, for the same reason as
    BofA's: the history is too short to rank against."""
    score = stax.frame["score"].dropna()
    state = (f"Range since {score.index[0]:%b %Y}: {score.min():.1f} to {score.max():.1f}"
             if len(score) > 1 else None)
    context = (_moved(float(score.iloc[-1] - score.iloc[-2]), "", score.index[-2])
               if len(score) > 1 else "first month on file")
    return {"key": SCHWAB, "label": "Schwab STAX (stock exposure)", "value": f"{score.iloc[-1]:.2f}",
            "state": state, "context": context, "foot": f"{score.index[-1]:%b %Y}"}


def meisler_tile(poll):
    """The newest Saturday poll's net spread (Up minus Down) against the week before, led
    by its rank among every poll in the file (`meisler_card.rank`, the count the card's
    history block titles itself with), from whichever end it is nearer. No percentile
    badge: about two years of polls is a rank, not a distribution."""
    net = poll.frame["net"]
    below, total = meisler_card.rank(poll)
    from_top = total - below + 1
    state = (f"{meisler_card._ordinal(from_top)} most bullish of {total} polls"
             if from_top <= below else
             f"{meisler_card._ordinal(below)} most bearish of {total} polls") if total > 1 else None
    if len(net) > 1:
        # Weekly, so the week before is named by its day, not only its month.
        prev = net.index[-2]
        context = (_moved(float(net.iloc[-1] - net.iloc[-2]), " points", prev)
                   .replace(f"from {prev:%b}", f"from {prev:%b} {prev.day}"))
    else:
        context = "first poll on file"
    return {"key": MEISLER, "label": "Meisler poll, net Up", "value": f"{net.iloc[-1]:+.1f}",
            "state": state, "context": context, "foot": _date(poll.last)}


def _tiles(tiles):
    esc = html.escape

    def context(t):
        # A survey tile leads its context with the crowd state on its lookback, in the
        # tile's own ink: the colour is the percentile's, and two colours on one tile
        # for two scales would contradict each other as often as not.
        state = (f'<b class="state">{esc(t["state"])}</b> · ' if t.get("state") else "")
        return f'<div class="ctx">{state}<span class="rest">{esc(t["context"])}</span></div>'

    def rank(t):
        # The badge, the gauge and the tier line: the same percentile three ways, for
        # the eye (colour), the hand (position) and the reader (words).
        pct, word, since = t["rank"]
        tier, words = sentiment.percentile_tier(pct, word)
        record = word in (sentiment.HIGHEST, sentiment.LOWEST)
        badge = (f'<div class="rank" title="{esc(t["pct"])}">'
                 + (esc(word.capitalize()) if record
                    else f'{esc(word)}<small> pctl</small>') + '</div>')
        body = (f'<div class="gauge" aria-hidden="true"><i style="left:{pct}%"></i></div>'
                f'<div class="tier">{esc(words)} since {since}</div>')
        return badge, body, tier

    def label(t, survey):
        # The label is a link to its survey's view, and its ::after covers the tile, so
        # the whole tile is the click target while the link stays one a keyboard and a
        # screen reader find (the page's script switches the view; the href is the same
        # hash the filter writes). A tile for both surveys has no view of its own.
        text = esc(t["label"])
        return text if survey == BOTH else f'<a href="#{survey}">{text}</a>'

    out = []
    for t in tiles:
        badge, body, tier = rank(t) if t.get("rank") else ("", "", sentiment.TIER_MID)
        survey = TILE_SURVEY.get(t["key"], BOTH)
        out.append(f'<div class="tile tier-{tier}" data-key="{esc(t["key"])}"'
                   f' data-survey="{survey}">'
                   f'<div class="head"><div class="label">{label(t, survey)}</div>{badge}</div>'
                   f'<div class="value">{esc(t["value"])}</div>'
                   + body + context(t)
                   + f'<div class="foot">{esc(t["foot"])}</div></div>')
    # Six tiles sit three by two; left to the auto-fit they went five and one.
    by3 = " by3" if len(tiles) == 6 else ""
    return (f'<div class="tiles{by3}" id="{READINGS_ID}" data-summary role="group" aria-label="Latest readings">'
            + "".join(out) + '</div>\n')


def _sub(subtitle, how=None):
    """A card's one-sentence subtitle and, closed under it, the rest."""
    esc = html.escape
    out = f'<div class="sub">{esc(subtitle)}</div>\n'
    if how:
        out += (f'<details class="how"><summary>{esc(sentiment.HOW_TO_READ_LABEL)}</summary>'
                f'<p>{esc(how)}</p></details>\n')
    return out


def lookback_payload(read, colors, palette):
    """Everything one lookback draws, as JSON-ready values."""
    return {
        "price": json.loads(sentiment.price_sentiment_figure(read, colors, palette).to_json()),
        "price" + NO_SPY: json.loads(sentiment.price_sentiment_figure(
            read, colors, palette, spy=False).to_json()),
        "columns": json.loads(sentiment.columns_figure(read, colors, palette).to_json()),
        "tiles": survey_tiles(read),
        "caption": sentiment.caption(read, local=False),
    }


def _rgb_prefix(hex_color):
    """'rgba(r, g, b,' as `plot_colors.hex_to_rgba` spells a colour, alpha left open."""
    h = hex_color.lstrip("#")
    return "rgba({}, {}, {},".format(*(int(h[i:i + 2], 16) for i in (0, 2, 4)))


def page_ink(text):
    """`text` (serialized figures) with the app's two text colours swapped for the
    page's, solid and translucent alike.

    The figures are the app's own (`sentiment`, `aaii_votes`, `aaii_allocation`), built
    once for the local `/sentiment` page and this one, and they colour their axis
    labels, annotations and neutral lines from `viz_constants`. Rather than thread a
    second theme through every figure builder, the published copy is recoloured as
    text on the way out: the two colours are unique to that role, which a test pins by
    requiring that neither survives anywhere on the page.
    """
    for app, page in ((vc.BRIGHTER_TEXT_COLOR, INK), (vc.TEXT_COLOR, INK_2)):
        for old, new in ((app.lower(), page), (app.upper(), page),
                         (_rgb_prefix(app), _rgb_prefix(page))):
            text = text.replace(old, new)
    return text


def _script_json(value):
    """JSON safe inside a <script> element: no `</` can close it early."""
    return json.dumps(value, separators=(",", ":")).replace("</", "<\\/")


#: Brings the current page's entry into view where the menu scrolls (a phone). It moves
#: the menu's own scroll position, never the page's. A page of this family runs it in a
#: script of its own after the body (not in the nav's markup, which stays
#: dbmf_tracker.sites.nav's tag for tag).
NAV_JS = ("(function(){var n=document.querySelector('nav.sites'),"
          "c=n&&n.querySelector('[aria-current]');if(!c){return;}"
          "n.scrollLeft+=c.getBoundingClientRect().left-n.getBoundingClientRect().left"
          "-(n.clientWidth-c.offsetWidth)/2;})();"
          # The "?" help: its trigger reports open or closed, and where popover="hint"
          # is unknown (Safari) it turns "auto" as it opens so a click outside closes it.
          "(function(){var b=document.querySelector('nav.sites .navhelp'),t=b&&document.getElementById('nav-help');if(!t){return;}t.setAttribute('role','tooltip');b.setAttribute('aria-expanded','false');t.addEventListener('toggle',function(e){b.setAttribute('aria-expanded',String(e.newState==='open'));});t.addEventListener('beforetoggle',function(e){if(e.newState==='open'&&t.getAttribute('popover')==='hint'&&t.popover!=='hint'){t.popover='auto';}});})();")


#: What the trend group is, for the menu's "?" list (its entry carries no hover text).
TREND_HELP = "Managed futures funds: " + ", ".join(name for name, _ in TREND)
NAV_HELP_ID = "nav-help"
NAV_HELP_LABEL = "What each page is"


def help_entries():
    """(name, what it is) for every public entry of the row, in the row's order."""
    return [(TREND_GROUP[0], TREND_HELP)] + [(name, SITE_TITLES[name]) for name, _ in SITES]


def nav_help(entries):
    """The "?" that closes the row and the list it opens: what each page is, in words a
    phone and a keyboard can reach (the entries' title attributes show on hover alone)."""
    rows = "".join(f"<dt>{html.escape(n)}</dt><dd>{html.escape(d)}</dd>" for n, d in entries)
    return (f'<button type="button" class="navhelp" popovertarget="{NAV_HELP_ID}" '
            f'popovertargetaction="show" interestfor="{NAV_HELP_ID}" '
            f'aria-label="{NAV_HELP_LABEL}">?</button>'
            f'<div id="{NAV_HELP_ID}" class="navtip" popover="hint"><dl>{rows}</dl></div>')


def site_nav(current):
    """Row one of the monitors header with `current` marked. The markup is
    dbmf_tracker.sites.nav's for a page outside the trend group, tag for tag."""
    links = [f'<a href="{TREND_GROUP[1]}">{TREND_GROUP[0]}</a>']
    for name, url in SITES:
        if name == CONTEXT_FROM:
            links.append('<span class="div" aria-hidden="true"></span>')
        mark = ' aria-current="page"' if name == current else ""
        links.append(f'<a href="{url}" title="{html.escape(SITE_TITLES[name])}"{mark}>{name}'
                     f'{new_chip_html(name)}</a>')
    return ('<div class="navs"><nav class="sites" aria-label="Monitors">' + "".join(links)
            + f'<a class="home" href="{HOME}">COT Analyzer &rarr;</a>'
            + nav_help(help_entries()) + '</nav></div>')


def _nav():
    return site_nav(CURRENT)


def _provisional(read):
    """The footer's sentence on the provisional weeks, as its own line, or nothing."""
    note = sentiment.provisional_note(read)
    return f'<p class="prov">{html.escape(note)}</p>' if note else ""


#: Where each survey is published, linked from its date in the header.
SOURCE_LINKS = {
    "NAAIM": "https://naaim.org/",
    "AAII": "https://www.aaii.com/",
    "AAII allocation": "https://www.aaii.com/",
    "BofA": "https://macenews.com/",
    "Schwab": "https://pressroom.aboutschwab.com/",
    "Meisler": "https://x.com/Chartfest1",
}


def _date(d):
    """Nov 6, 2026: the fund pages' date spelling, without a platform-specific %-d."""
    return f"{d:%b} {d.day}, {d:%Y}"


def _header(read, allocation=None, bofa=None, stax=None, meisler=None):
    """The fund pages' header block: eyebrow, accent ticker in the title, and the as-of
    on the right. The as-of names the newest week each survey has (and the allocation
    survey's newest month, when its cards are on the page), and only that:
    the build stamp stays out of the visible page because the publisher compares
    rebuilds with only the JSON stamp masked, so a visible one would force a push
    every run whether or not a reader could see a change.
    """
    def part(name, when):
        # Each date is the link to its source: the line under it named two of the
        # five sources (naaim.org and aaii.com) and none of the later three.
        return f'<a href="{SOURCE_LINKS[name]}" rel="noopener">{name} <b>{when}</b></a>'

    parts = [part(label, _date(read.last[key]))
             for key, label in (("naaim", "NAAIM"), ("aaii", "AAII")) if key in read.last]
    if allocation is not None:
        parts.append(part("AAII allocation", f"{allocation.last:%b %Y}"))
    if bofa is not None:
        parts.append(part("BofA", f"{bofa.last:%b %Y}"))
    if stax is not None:
        parts.append(part("Schwab", f"{stax.last:%b %Y}"))
    if meisler is not None:
        parts.append(part("Meisler", _date(meisler.last)))
    asof = "Through " + " · ".join(parts) if parts else ""
    eyebrow = header_eyebrow(allocation, bofa=bofa, stax=stax, meisler=meisler)
    return ('<header class="top"><div>'
            f'<div class="eyebrow">{html.escape(eyebrow)}</div>'
            f'<h1><span class="tk">{html.escape(H1_TICKER)}</span>'
            f'{" " + html.escape(H1_REST) if H1_REST else ""}</h1>'
            f'</div><div class="asof">{asof}</div></header>')


def header_eyebrow(allocation=None, **later):
    """The eyebrow: AAII and NAAIM, then each later source whose card is on the page
    (`later`: bofa, meisler, stax, each its card's read or None)."""
    base = EYEBROW if allocation is None else EYEBROW_ALLOCATION
    head, tail = base.rsplit(" · ", 1)
    more = [name for key, name in EYEBROW_MORE if later.get(key) is not None]
    return " · ".join([head, *more, tail])


def base_css():
    """The stylesheet every page of this family opens with: the tokens, the monitors'
    header, the readings tiles and the card with its subtitle and "How to read this".
    One function so the surveys page and the market internals page
    (`market_internals_static`) cannot drift apart rule by rule, which is how the
    internals page came to sit on the old page colour and width (2026-11-15)."""
    return f""":root {{ --page: {PAGE_COLOR}; --ink: {INK}; --ink-2: {INK_2};
  --muted: {MUTED}; --line: {LINE_COLOR}; --surface: {SURFACE_COLOR};
  --wash: rgba(255,255,255,0.06); --accent: {vc.BLUE_BACKGROUND}; --ticker: {TICKER_COLOR};
  --sans: "Public Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace; }}
*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{ background: var(--page); color: var(--ink-2); margin: 0; font-family: var(--sans); }}
body {{ padding-inline: {PAGE_GUTTER_PX}px; padding-block: 28px 56px; }}
main {{ max-width: {PAGE_MAX_WIDTH_PX}px; margin: 0 auto; }}
/* The header is the fund pages' (dbmf-tracker's templates), rule for rule, so the
   four monitors read as one set: the Monitors row, then eyebrow, accent ticker and
   title on the left and the as-of on the right. Only the theme differs, this page
   being dark on the app's own colours. */
.navs {{ margin-bottom: 14px; }}
nav.sites {{ display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; font-size: 12.5px; }}
nav.sites a {{ color: var(--ink-2); text-decoration: none; padding: 3px 9px; border-radius: 6px; border: 1px solid transparent; white-space: nowrap; }}
nav.sites a:hover {{ background: var(--wash); color: var(--ink); }}
nav.sites a[aria-current] {{ color: var(--ink); font-weight: 600; border-color: var(--line); background: var(--surface); }}
nav.sites a:focus-visible {{ outline: 2px solid var(--ticker); outline-offset: 1px; }}
nav.sites .div {{ width: 1px; height: 14px; background: var(--line); margin: 0 3px; }}
nav.sites .home {{ margin-left: auto; }}
nav.sites .new {{ margin-left: 5px; padding: 0 5px; border-radius: 4px; font-size: 9.5px; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; vertical-align: 1px; color: #fff; background: var(--ticker); }}
header.top {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px 24px; margin-bottom: 14px; }}
/* The fund pages' body sets 14px/1.5 and their header inherits it; here only the header
   takes it, so the cards keep their own text metrics while the eyebrow and title land
   on the same pixels as theirs. */
nav.sites, header.top {{ line-height: 1.5; }}
.eyebrow {{ font-size: 11px; letter-spacing: .09em; text-transform: uppercase; color: var(--muted); font-weight: 600; }}
h1 {{ color: var(--ink); margin: 2px 0 0; font-size: 26px; line-height: 1.15; font-weight: 700; letter-spacing: -.01em; text-wrap: balance; }}
h1 .tk {{ font-family: var(--mono); font-weight: 600; color: var(--ticker); }}
.asof {{ color: var(--ink-2); font-size: 13px; text-align: right; }}
.asof b {{ color: var(--ink); font-weight: 600; }}
.asof a {{ color: var(--ink-2); text-decoration-color: var(--line); text-underline-offset: 3px; }}
.asof a:hover {{ text-decoration-color: currentColor; }}
/* On a phone the menu is one row that scrolls sideways (it wrapped to three rows above
   the title, 2026-12-26), with the current page brought into view by site_nav's
   script and each edge faded where more of the row lies beyond it. */
@property --nav-fade-start {{ syntax: "<length>"; inherits: false; initial-value: 0px; }}
@property --nav-fade-end {{ syntax: "<length>"; inherits: false; initial-value: 0px; }}
@keyframes nav-fade-start {{ to {{ --nav-fade-start: 2rem; }} }}
@keyframes nav-fade-end {{ from {{ --nav-fade-end: 2rem; }} }}
@media (max-width: 600px) {{
  nav.sites {{ flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; scroll-padding-inline: 2rem; }}
  nav.sites::-webkit-scrollbar {{ display: none; }}
  nav.sites a {{ flex: none; padding: 7px 10px; }}
  @supports (animation-timeline: scroll()) {{
    nav.sites {{
      mask: linear-gradient(black, black) no-clip subtract,
        linear-gradient(to right, black, transparent) 0 0 / var(--nav-fade-start) 100% no-repeat no-clip,
        linear-gradient(to right, transparent, black) 100% 0 / var(--nav-fade-end) 100% no-repeat no-clip;
      animation: nav-fade-start linear both, nav-fade-end linear both;
      animation-timeline: scroll(self inline);
      animation-range: 0 2rem, calc(100% - 2rem) 100%;
    }}
  }}
}}
/* The "?" that closes the menu opens a list of what each page is. It replaced the entries'
   title attributes as the place a reader finds that, since a phone and a keyboard never
   show a title. A click or tap opens it everywhere (popovertarget), hover and focus too
   where interestfor is native; it sits under the "?" where anchor positioning exists and
   is the browser's centered popover elsewhere. On a phone the "?" stays at the row's
   right edge while the row scrolls under it. */
nav.sites .navhelp {{ flex: none; width: 22px; height: 22px; padding: 0; margin-left: 4px; border: 1px solid var(--line); border-radius: 50%; background: var(--surface); color: var(--ink-2); font-family: inherit; font-size: 11px; font-weight: 600; line-height: 1; cursor: pointer; anchor-name: --nav-help; }}
nav.sites .navhelp:hover, nav.sites .navhelp[aria-expanded="true"] {{ color: var(--ink); border-color: var(--ink-2); }}
nav.sites .navhelp:focus-visible {{ outline: 2px solid var(--ink-2); outline-offset: 1px; }}
.navtip {{ max-width: min(330px, calc(100vw - 24px)); padding: 9px 11px; border: 1px solid var(--line); border-radius: 6px; background: var(--surface); color: var(--ink); font-size: 12.5px; line-height: 1.45; box-shadow: 0 6px 18px rgba(0, 0, 0, .45); }}
.navtip:not([popover]) {{ display: none; }}
.navtip dl {{ margin: 0; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 12px; }}
.navtip dt {{ font-weight: 600; white-space: nowrap; }}
.navtip dd {{ margin: 0; color: var(--ink-2); }}
@supports (position-area: block-end) {{
  .navtip {{ position-anchor: --nav-help; inset: auto; margin: 6px 0; position-area: block-end span-inline-start; position-try-fallbacks: flip-inline, flip-block, flip-block flip-inline; }}
}}
@media (max-width: 600px) {{
  nav.sites .navhelp {{ position: sticky; right: 0; z-index: 1; width: 34px; height: 33px; margin-left: 6px; border-radius: 6px; font-size: 13px; }}
  @supports (animation-timeline: scroll()) {{ nav.sites {{ mask-position: 0 0, 0 0, right 40px top 0; }} }}
}}
@media (max-width: 600px) {{ nav.sites .home {{ margin-left: 0; }} nav.sites .div {{ display: none; }} .asof {{ text-align: left; }} .card {{ padding: 10px 6px; }} }}
/* The readings strip: label and percentile badge, value, gauge, tier line, context,
   date. The tier (sentiment.percentile_tier) sets --tone: warm toward the history's
   highs, cool toward its lows, none in between; filled past 90 and 10, outlined past
   80 and 20. Values and words stay in the ink tokens. */
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-bottom: 12px; }}
.tile {{ --tone: var(--muted); background: var(--surface); border: 1px solid var(--line); border-left: 3px solid var(--line); border-radius: 6px; padding: 10px 14px; }}
.tile.tier-top, .tile.tier-high {{ --tone: {TONE_HIGH}; }}
.tile.tier-bottom, .tile.tier-low {{ --tone: {TONE_LOW}; }}
.tile:not(.tier-mid) {{ border-left-color: var(--tone); }}
.tile .head {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }}
.tile .label {{ font-size: 0.8rem; color: var(--ink-2); }}
.tile .rank {{ font-size: 0.8rem; font-weight: 600; line-height: 1.3; white-space: nowrap; padding: 1px 8px; border-radius: 999px;
  border: 1px solid var(--line); color: var(--ink-2); }}
.tile .rank small {{ font-size: 0.7rem; font-weight: 500; }}
.tile.tier-high .rank, .tile.tier-low .rank {{ border-color: var(--tone); color: var(--tone); }}
.tile.tier-top .rank, .tile.tier-bottom .rank {{ background: var(--tone); border-color: var(--tone); color: var(--page); }}
.tile .value {{ font-size: 1.75rem; font-weight: 600; line-height: 1.2; color: var(--ink); }}
.tile .gauge {{ position: relative; height: 4px; border-radius: 2px; background: rgba(255,255,255,0.12); margin: 8px 5px 6px; }}
.tile .gauge::after {{ content: ""; position: absolute; left: 50%; top: -3px; width: 1px; height: 10px; background: var(--muted); }}
.tile .gauge i {{ position: absolute; top: 50%; width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%;
  background: var(--tone); box-shadow: 0 0 0 2px var(--surface); z-index: 1; }}
.tile.tier-mid .gauge i {{ background: var(--ink-2); }}
.tile .tier {{ font-size: 0.85rem; font-weight: 600; color: var(--ink); }}
.tile:not(.tier-mid) .tier {{ color: var(--tone); }}
.tile .ctx {{ font-size: 0.82rem; color: var(--ink-2); }}
.tile .state {{ font-weight: 600; color: var(--ink); }}
.tile .foot {{ font-size: 0.75rem; color: var(--muted); margin-top: 2px; }}
@media (max-width: 600px) {{
  .tiles {{ grid-template-columns: minmax(0, 1fr); gap: 6px; }}
  .tile {{ padding: 8px 12px; }}
  .tile .value {{ font-size: 1.5rem; }}
}}
.lookback, .pick {{ display: flex; align-items: center; gap: 6px; font-size: 0.8rem; margin-bottom: 14px; }}
.lookback button, .pick button {{ background: var(--accent); color: var(--ink); border: 1px solid transparent; border-radius: 3px;
  font-size: 10px; padding: 2px 8px; cursor: pointer; }}
.lookback button[aria-pressed="true"], .pick button[aria-pressed="true"] {{ border-color: var(--ink); }}
.switches {{ display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 0.8rem; margin: 2px 0 8px; }}
.switches > span {{ display: flex; align-items: center; gap: 6px; }}
.switches button {{ background: var(--accent); color: var(--ink); border: 1px solid transparent; border-radius: 3px;
  font-size: 10px; padding: 2px 8px; cursor: pointer; }}
.switches button[aria-pressed="true"] {{ border-color: var(--ink); }}
.card {{ background: var(--surface); border: 1px solid var(--line); border-radius: 6px; padding: 12px 16px; margin-bottom: 12px; }}
.card h2 {{ color: var(--ink); font-size: 0.95rem; font-weight: 400; margin: 0 0 3px; }}
/* The subtitle and its "How to read this" share one line while the help is closed
   (2026-11-12, 17px back on every card); opened, the help drops to its own line. */
.card .sub {{ font-size: 0.8rem; display: inline; margin-right: 10px; }}
.card .how {{ font-size: 0.8rem; display: inline-block; margin: 0 0 6px; }}
.card .how[open] {{ display: block; margin-top: 2px; }}
.card .how summary {{ cursor: pointer; width: fit-content; color: var(--ink); }}
.card .how p {{ margin: 4px 0 0; }}
"""


def render(reads, colors, palette, generated_at=None, clientside_js=None, votes=None,
           allocation=None, naaim=None, say_do=None, bofa=None, stax=None, meisler=None):
    """The page for `reads`, a {lookback years: SentimentRead} with the default included,
    `naaim` (`naaim_card.read()`), `votes` (`aaii_votes.read()`), `allocation`
    (`aaii_allocation.read()`), `say_do` (`aaii_say_do.read()`), `bofa`
    (`bofa_card.read()`), `stax` (`stax_card.read()`) and `meisler` (`meisler_card.read()`),
    each of whose cards is left out when it is None.

    Raises ValueError when the default lookback is missing or any read is empty, so a
    failed store read stops the publish rather than putting an empty page up.
    """
    if sentiment.DEFAULT_LOOKBACK not in reads:
        raise ValueError(f"no read for the default lookback ({sentiment.DEFAULT_LOOKBACK}y)")
    for years, read in reads.items():
        if read.frame.empty:
            raise ValueError(f"the {years}y read is empty (awaiting {', '.join(read.awaiting)})")
    payload = {str(y): lookback_payload(r, colors, palette) for y, r in sorted(reads.items())}
    for suffix, spy in (("", True), (NO_SPY, False)):
        payload[PRICE_RAW_KEY + suffix] = json.loads(sentiment.price_sentiment_figure(
            reads[sentiment.DEFAULT_LOOKBACK], colors, palette,
            scale=sentiment.SCALE_RAW, spy=spy).to_json())
    pct_blocks = percentiles_card.figures(colors, palette, naaim, votes)
    if pct_blocks:
        payload[PERCENTILES_KEY] = {key: json.loads(fig.to_json()) for key, fig in pct_blocks}
    if naaim is not None:
        payload[NAAIM_KEY] = {block: json.loads(fig.to_json()) for block, fig
                              in zip(NAAIM_BLOCKS, naaim_card.figures(naaim, colors, palette))}
    if votes is not None:
        payload[VOTES_KEY] = {half: json.loads(fig.to_json()) for half, fig
                              in zip(VOTES_HALVES, aaii_votes.figures(votes, colors))}
    if allocation is not None:
        payload[ALLOCATION_KEY] = {
            block: json.loads(fig.to_json()) for block, fig
            in zip(ALLOCATION_BLOCKS, aaii_allocation.figures(allocation, colors))}
        spy = reads[sentiment.DEFAULT_LOOKBACK].frame.get("spy")
        payload[ALLOCATION_PRICE_KEY] = json.loads(
            aaii_allocation.price_figure(allocation, spy, colors).to_json())
    if bofa is not None:
        payload[BOFA_KEY] = {block: json.loads(fig.to_json()) for block, fig
                             in zip(BOFA_BLOCKS, bofa_card.figures(bofa))}
    if stax is not None:
        payload[STAX_KEY] = {block: json.loads(fig.to_json()) for block, fig
                             in zip(STAX_BLOCKS, stax_card.figures(stax))}
    if meisler is not None:
        payload[MEISLER_KEY] = {block: json.loads(fig.to_json()) for block, fig
                                in zip(meisler_card.blocks(meisler), meisler_card.figures(
                                    meisler, reads[sentiment.DEFAULT_LOOKBACK].frame.get("spy")))}
    if say_do is not None:
        payload[SAY_DO_KEY] = json.loads(aaii_say_do.figure(
            say_do, reads[sentiment.DEFAULT_LOOKBACK].frame.get("spy"), colors).to_json())
    default = payload[str(sentiment.DEFAULT_LOOKBACK)]
    stamp = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    js = clientside_js if clientside_js is not None else CLIENTSIDE_JS.read_text(encoding="utf-8")
    esc = html.escape

    pressed = {y: "true" if y == sentiment.DEFAULT_LOOKBACK else "false" for y in reads}
    buttons = "".join(f'<button type="button" data-years="{y}" aria-pressed="{pressed[y]}">'
                      f'{y}Y</button>' for y in sorted(reads))
    scale_buttons = "".join(
        f'<button type="button" data-scale="{v}" aria-pressed='
        f'"{"true" if v == sentiment.SCALE_INDEX else "false"}">{esc(label)}</button>'
        for v, label in sentiment.SCALES)
    switches = (f'<div class="switches"><span role="group" aria-label="Scale"><span>Scale'
                f'</span>{scale_buttons}</span><span role="group" aria-label="SPY drawdown '
                'shading"><span>SPY drawdown shading</span>'
                '<button type="button" data-bands="on" aria-pressed="true">On</button>'
                '<button type="button" data-bands="off" aria-pressed="false">Off</button>'
                '</span><span role="group" aria-label="SPY panel"><span>SPY panel</span>'
                '<button type="button" data-spy="on" aria-pressed="true">On</button>'
                '<button type="button" data-spy="off" aria-pressed="false">Off</button>'
                '</span></div>')
    notes = "".join(f"<p>{esc(p)}</p>" for p in default["caption"])
    # The allocation survey's tile and notes are not rewritten by the lookback toggle:
    # nothing in them depends on the lookback.
    tiles = list(default["tiles"])
    allocation_notes = ""
    if allocation is not None:
        tiles.append(stocks_tile(allocation))
        allocation_notes = (f'<div class="notes" id="{ALLOCATION_NOTES_ID}"'
                            f' data-survey="{AAII}">'
                            + "".join(f"<p>{esc(p)}</p>"
                                      for p in aaii_allocation.caption(allocation))
                            + '</div>')
    sources = SOURCES if allocation is None else SOURCES_ALLOCATION
    if bofa is not None:
        sources = sources.replace(", SPY total", f", {bofa_card.SOURCE}, SPY total")
    if stax is not None:
        sources = sources.replace(", SPY total", f", {stax_card.SOURCE}, SPY total")
    if meisler is not None:
        sources = sources.replace(", SPY total", f", {meisler_card.SOURCE}, SPY total")
    # A survey's button is on the page only when its card is.
    if bofa is not None:
        tiles.append(bofa_tile(bofa))
    if stax is not None:
        tiles.append(stax_tile(stax))
    if meisler is not None:
        tiles.append(meisler_tile(meisler))
    absent = {v for v, card in ((BOFA, bofa), (SCHWAB, stax), (MEISLER, meisler)) if card is None}
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(TITLE)}</title>
<meta name="description" content="{esc(DESCRIPTION)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap">
<style>
{base_css()}.votes-grid {{ display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px 24px; }}
.votes-grid > .wide {{ grid-column: 1 / -1; }}
@media (min-width: {aaii_votes.VOTES_SIDE_BY_SIDE_MIN_PX}px) {{ .votes-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
@media (min-width: {aaii_votes.THREE_ACROSS_MIN_PX}px) {{ .votes-grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} .votes-grid.two {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.notes p, footer {{ font-size: 0.8rem; line-height: 1.45; }}
footer {{ color: var(--muted); border-top: 1px solid var(--line); margin-top: 18px; padding-top: 10px; }}
footer .prov {{ margin: 0 0 6px; }}
/* Folding: the card title is the toggle; a folded card keeps only its title. */
.card h2 .fold {{ all: unset; cursor: pointer; display: inline-flex; align-items: baseline; gap: 6px; }}
.card h2 .fold::before {{ content: "\\25BE"; color: var(--muted); display: inline-block; width: 0.8em; transition: transform 0.15s; }}
.card.folded h2 .fold::before {{ transform: rotate(-90deg); }}
.card h2 .fold:focus-visible {{ outline: 1px solid var(--ink); outline-offset: 2px; }}
.card.folded > :not(h2) {{ display: none; }}
.card.folded h2 {{ margin: 0; }}
.off {{ display: none !important; }}
/* The survey filter wraps: seven buttons ran off a phone's right edge (2026-12-26). */
.pick {{ flex-wrap: wrap; }}
@media (min-width: 601px) {{ .tiles.by3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} }}
/* A tile opens its survey's view: the label's link is stretched over the tile. The
   badge stays above it so its own hover text still shows. */
.tile {{ position: relative; }}
.tile .label a {{ color: inherit; text-decoration: none; }}
.tile .label a::after {{ content: ""; position: absolute; inset: 0; border-radius: 6px; }}
.tile:has(.label a:hover) {{ box-shadow: 0 0 0 1px var(--muted); }}
.tile .label a:focus-visible {{ outline: none; }}
.tile .label a:focus-visible::after {{ outline: 2px solid var(--ticker); outline-offset: 1px; }}
.tile .rank {{ position: relative; z-index: 1; }}
/* The price card's controls on one wrapping row: the lookback, then its switches. */
.controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 18px; margin: 2px 0 8px; }}
.controls .lookback, .controls .switches {{ margin: 0; }}
/* A finger needs more than a mouse (the internals page's rule, for every switch here). */
@media {PHONE_QUERY} {{
  .pick button, .lookback button, .switches button {{ font-size: 12px; padding: 7px 12px; }}
  .card .how summary {{ padding: 6px 0; }}
}}
/* A card's notes sit under its chart, and its one caveat above it. */
.card .notes {{ margin-top: 10px; border-top: 1px solid var(--line); padding-top: 8px; color: var(--ink-2); }}
.card .notes p {{ margin: 0 0 6px; }}
.card .caveat {{ margin: 0 0 8px; font-size: 0.8rem; line-height: 1.45; color: var(--ink-2); }}
#{COLUMNS_ID} .annotation, #{COLUMNS_ID} .annotation * {{ cursor: pointer; }}
</style>
<script src="{plotly_js_url()}" charset="utf-8"></script>
</head>
<body>
<main>
{_nav()}
{_header(reads[sentiment.DEFAULT_LOOKBACK], allocation, bofa, stax, meisler)}
{_survey_filter(absent)}{_tiles(tiles)}{_percentiles_card([k for k, _ in pct_blocks]) if pct_blocks else ""}{_naaim_card() if naaim is not None else ""}{_votes_card() if votes is not None else ""}{_allocation_card() if allocation is not None else ""}{_allocation_price_card(allocation_notes) if allocation is not None else ""}{_say_do_card() if say_do is not None else ""}{_bofa_card() if bofa is not None else ""}{_stax_card() if stax is not None else ""}{_meisler_card(meisler_card.blocks(meisler)) if meisler is not None else ""}
{_card_open(sentiment.PRICE_TITLE, PRICE_ID, BOTH, summary=True)}{_sub(sentiment.PRICE_SUBTITLE, sentiment.PRICE_HOW_TO_READ)}<p class="caveat">{esc(sentiment.STUDY_LEAD)}</p><div class="controls"><div class="lookback" data-survey="{BOTH}" data-summary role="group" aria-label="Index lookback"><span>Index lookback</span>{buttons}</div>{switches}</div><div id="{PRICE_ID}"><div class="plot"></div></div><div class="notes" id="notes" data-survey="{BOTH}">{notes}</div></section>
{_card_open(sentiment.COLUMNS_TITLE, COLUMNS_ID, BOTH)}{_sub(sentiment.COLUMNS_SUBTITLE, sentiment.COLUMNS_HOW_TO_READ)}<div id="{COLUMNS_ID}"><div class="plot"></div></div></section>
<footer>{_provisional(reads[sentiment.DEFAULT_LOOKBACK])}{esc(sources)} Not investment advice.</footer>
</main>
<script>{NAV_JS}</script>
<script>window.SURVEYS_META={{"generated_at":"{esc(stamp)}"}};</script>
<script type="application/json" id="surveys-data">{page_ink(_script_json(payload))}</script>
<script>window.dash_clientside = {{no_update: null}};</script>
<script>
{js}
</script>
<script>
(function () {{
  var DATA = JSON.parse(document.getElementById('surveys-data').textContent);
  var CONFIG = {{displayModeBar: false, responsive: true}};
  var IDS = ['{PRICE_ID}', '{COLUMNS_ID}'];
  // Drawn once (no lookback), re-fitted on zoom like the two above.
  var ONCE = {{'{ALLOCATION_PRICE_ID}': '{ALLOCATION_PRICE_KEY}', '{SAY_DO_ID}': '{SAY_DO_KEY}'}};
  var KEYS = {{'{PRICE_ID}': 'price', '{COLUMNS_ID}': 'columns'}};
  var refit = window.dash_clientside.clientside.autoscale_y_axes;
  var PHONE = window.matchMedia('{PHONE_QUERY}').matches;
  var HIDDEN = PHONE ? {_script_json(list(PHONE_HIDDEN_RANGES))} : [];
  // Extra height on a phone, by chart: the legend rows Plotly takes out of the plot.
  var ROOM = {{'{PRICE_ID}': {PHONE_LEGEND_ROOM_PX}}};
  function plotOf(id) {{ return document.querySelector('#' + id + ' .plot'); }}
  function fitted(layout, id) {{
    // A copy, every draw. Plotly writes a reader's kept zoom into the layout object
    // it is handed, so an embedded figure drawn twice came back carrying a zoom as
    // if it were its own opening range; Plotly then took the zoom for the page's
    // doing, stopped tracking it, and the next figure opened unzoomed (found
    // 2026-11-19, as read then a lookback flip then index). The embedded figures
    // stay as rendered.
    layout = JSON.parse(JSON.stringify(layout));
    var rs = layout.xaxis && layout.xaxis.rangeselector;
    if (!PHONE || !rs) {{ return layout; }}
    var buttons = rs.buttons.filter(function (b) {{ return HIDDEN.indexOf(b.label) < 0; }});
    // Lifted above the top panel's title: on a phone the seven buttons span the plot,
    // and level with the title they drew over it. The figure grows by the lift (and
    // by its legend's extra rows), so the plot keeps the height it has on a desktop.
    var margin = Object.assign({{}}, layout.margin);
    margin.t = (margin.t || 0) + {PHONE_BUTTON_LIFT_PX};
    var height = (layout.height || 450) + {PHONE_BUTTON_LIFT_PX} + (ROOM[id] || 0);
    var plotH = height - margin.t - (margin.b || 0);
    // On top of any lift the figure has already (the price card without its SPY panel).
    var lifted = Object.assign({{}}, rs, {{buttons: buttons, yanchor: 'bottom',
                                          y: (rs.y || 1) + {PHONE_BUTTON_LIFT_PX} / plotH}});
    var out = Object.assign({{}}, layout, {{margin: margin, height: height}});
    out.xaxis = Object.assign({{}}, layout.xaxis, {{rangeselector: lifted}});
    // The weekly charts open on fewer years: five is a scribble at this width.
    if (IDS.indexOf(id) >= 0 && layout.xaxis.range) {{
      var start = new Date(layout.xaxis.range[0]);
      start.setFullYear(start.getFullYear() + {sentiment.OPEN_YEARS - sentiment.PHONE_OPEN_YEARS});
      var from = start.toISOString().slice(0, 10);
      Object.keys(out).forEach(function (k) {{
        if (k.indexOf('xaxis') === 0 && out[k].range) {{
          out[k] = Object.assign({{}}, out[k], {{range: [from, out[k].range[1]]}});
        }}
      }});
    }}
    return out;
  }}
  // After a draw: every x axis on the reader's window, then the y axes fitted to it
  // by the rule a zoom uses (clientside.js, sync_x_then_refit). The range buttons
  // write the top axis alone, so a redraw keeps the zoom there and the panels under
  // it come back on the opening window.
  function refitNow(id) {{
    try {{ window.dash_clientside.clientside.sync_x_then_refit(id); }} catch (e) {{ console.error(e); }}
  }}
  // The price card's switches. The as-read figure is one for every lookback; the
  // shading is every shape and trace in a drawdown legend group, dropped here.
  var YEARS = {sentiment.DEFAULT_LOOKBACK}, SCALE = '{sentiment.SCALE_INDEX}', BANDS = true, SPY = true;
  function isBand(o) {{ return (o.legendgroup || '').indexOf('drawdown') === 0; }}
  // The survey filter: '{SUMMARY}' (the opening view), '{ALL}', or one survey's name, as its button carries it. On the price chart it drops the
  // other survey's traces, named for their survey ("NAAIM ...", "AAII ...").
  var FILTER = '{SUMMARY}';
  function wide() {{ return FILTER === '{ALL}' || FILTER === '{SUMMARY}'; }}
  function otherSurvey(t) {{
    var n = t.name || '';
    return (FILTER === '{NAAIM}' && n.indexOf('AAII') === 0) ||
           (FILTER === '{AAII}' && n.indexOf('NAAIM') === 0);
  }}
  function priceFigure(d) {{
    var sfx = SPY ? '' : '{NO_SPY}';
    var fig = SCALE === '{sentiment.SCALE_RAW}' ? DATA['{PRICE_RAW_KEY}' + sfx] : d['price' + sfx];
    if (BANDS && wide()) {{ return fig; }}
    var layout = BANDS ? fig.layout : Object.assign({{}}, fig.layout, {{shapes: (
      fig.layout.shapes || []).filter(function (s) {{ return !isBand(s); }})}});
    return {{data: fig.data.filter(function (t) {{
      return !(otherSurvey(t) || (!BANDS && isBand(t))); }}), layout: layout}};
  }}
  // The columns chart with its folded panels taken out. Each panel is a y axis; the
  // first annotations are the panels' titles, top to bottom (make_subplots order). The
  // gaps between panels (each title's room) are kept in pixels, an open panel keeps
  // its height, a folded one drops to nothing and its traces hide; the figure's height
  // is what is left, so nothing under the chart moves into a hole.
  var PANELS = (function () {{
    try {{ return JSON.parse(localStorage.getItem('{PANEL_STORE_KEY}')) || []; }}
    catch (e) {{ return []; }}
  }})();
  function columnsFigure(fig) {{
    var layout = JSON.parse(JSON.stringify(fig.layout));
    var axes = Object.keys(layout).filter(function (k) {{ return /^yaxis\\d*$/.test(k); }})
      .sort(function (a, b) {{ return layout[b].domain[1] - layout[a].domain[1]; }});
    var m = layout.margin || {{}}, t = m.t || 0, b = m.b || 0;
    var plotH = layout.height - t - b, prevBottom = 0, newPlotH = 0;
    var rows = axes.map(function (ax, i) {{
      var top = (1 - layout[ax].domain[1]) * plotH;
      var h = (layout[ax].domain[1] - layout[ax].domain[0]) * plotH;
      var row = {{ax: ax, gap: top - prevBottom, h: PANELS.indexOf(i) >= 0 ? 0 : h,
                 folded: PANELS.indexOf(i) >= 0}};
      prevBottom = top + h;
      newPlotH += row.gap + row.h;
      return row;
    }});
    newPlotH += plotH - prevBottom;
    var cursor = 0, hidden = {{}};
    rows.forEach(function (r, i) {{
      cursor += r.gap;
      var hi = 1 - cursor / newPlotH;
      cursor += r.h;
      var lo = r.folded ? Math.max(0, hi - 0.001) : 1 - cursor / newPlotH;
      layout[r.ax].domain = [lo, hi];
      if (r.folded) {{
        layout[r.ax].visible = false;
        hidden[r.ax.replace('yaxis', 'y')] = true;
      }}
      var ann = layout.annotations[i];
      ann.y = hi;
      ann.captureevents = true;
      // On a phone a row's sentence ran off the right edge; the card's "How to read
      // this" carries all four, so the row keeps its name alone.
      ann.text = (r.folded ? '\u25b8 ' : '\u25be ') + (PHONE ? ann.text.split('<br>')[0] : ann.text);
    }});
    layout.height = newPlotH + t + b;
    var data = fig.data.map(function (tr) {{
      return hidden[tr.yaxis || 'y'] ? Object.assign({{}}, tr, {{visible: false}}) : tr;
    }});
    return {{data: data, layout: layout}};
  }}
  function drawColumns() {{
    var fig = columnsFigure(DATA[String(YEARS)].columns);
    var done = Plotly.react(plotOf('{COLUMNS_ID}'), fig.data,
                            fitted(fig.layout, '{COLUMNS_ID}'), CONFIG);
    Promise.resolve(done).then(function () {{ refitNow('{COLUMNS_ID}'); }});
  }}
  function drawPrice() {{
    var fig = priceFigure(DATA[String(YEARS)]);
    var done = Plotly.react(plotOf('{PRICE_ID}'), fig.data, fitted(fig.layout, '{PRICE_ID}'), CONFIG);
    Promise.resolve(done).then(function () {{ refitNow('{PRICE_ID}'); }});
  }}
  function draw(years, first) {{
    YEARS = years;
    var d = DATA[String(years)];
    IDS.forEach(function (id) {{
      // As read does not follow the lookback, so a flip leaves that chart alone.
      if (id === '{PRICE_ID}' && !first && SCALE === '{sentiment.SCALE_RAW}') {{ return; }}
      var fig = id === '{PRICE_ID}' ? priceFigure(d)
        : id === '{COLUMNS_ID}' ? columnsFigure(d[KEYS[id]]) : d[KEYS[id]];
      var fn = first ? Plotly.newPlot : Plotly.react;
      var done = fn(plotOf(id), fig.data, fitted(fig.layout, id), CONFIG);
      // A first draw on a desktop is already fitted to its window by the server. A
      // phone opens on a shorter one, and a flip keeps the reader's x zoom but not
      // the y ranges fitted to it, so both are fitted again here.
      if (PHONE || !first) {{ Promise.resolve(done).then(function () {{ refitNow(id); }}); }}
    }});
    d.tiles.forEach(function (t) {{
      var tile = document.querySelector('#{READINGS_ID} [data-key="' + t.key + '"]');
      if (!tile) {{ return; }}
      tile.querySelector('.value').textContent = t.value;
      var state = tile.querySelector('.state');
      if (state) {{ state.textContent = t.state; }}
      tile.querySelector('.rest').textContent = t.context;
      tile.querySelector('.foot').textContent = t.foot;
    }});
    var notes = document.getElementById('notes');
    notes.textContent = '';
    d.caption.forEach(function (t) {{
      var p = document.createElement('p'); p.textContent = t; notes.appendChild(p);
    }});
    document.querySelectorAll('.lookback button').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.dataset.years === String(years) ? 'true' : 'false');
    }});
  }}
  draw({sentiment.DEFAULT_LOOKBACK}, true);
  plotOf('{COLUMNS_ID}').on('plotly_clickannotation', function (ev) {{
    var i = ev.index, at = PANELS.indexOf(i);
    if (at >= 0) {{ PANELS.splice(at, 1); }} else {{ PANELS.push(i); }}
    try {{ localStorage.setItem('{PANEL_STORE_KEY}', JSON.stringify(PANELS)); }} catch (e) {{}}
    drawColumns();
  }});
  // Every other chart is drawn when its card is first shown, not at load: the page
  // opens on the summary, and drawing all thirty-odd charts behind it (two dozen of
  // them hidden) was most of the load on a phone (2026-12-26). A chart is drawn once,
  // at the width it has when shown.
  var GRID = {_script_json([list(c) for c in GRID_CARDS])};
  function drawShown() {{
    GRID.forEach(function (card) {{
      var id = card[0], blocks = DATA[card[1]];
      if (!blocks) {{ return; }}
      Object.keys(blocks).forEach(function (half) {{
        var el = document.querySelector('#' + id + ' [data-half="' + half + '"]');
        if (!el || el.dataset.drawn || el.offsetParent === null) {{ return; }}
        el.dataset.drawn = '1';
        var layout = blocks[half].layout;
        // A block across the whole card is long and low at its half-width height.
        if (el.classList.contains('wide') && !PHONE) {{
          layout = Object.assign({{}}, layout, {{ height: {meisler_card.WIDE_HEIGHT} }});
        }}
        Plotly.newPlot(el, blocks[half].data, layout, CONFIG);
      }});
    }});
    Object.keys(ONCE).forEach(function (id) {{
      var fig = DATA[ONCE[id]], el = plotOf(id);
      if (!fig || el.dataset.drawn || el.offsetParent === null) {{ return; }}
      el.dataset.drawn = '1';
      Plotly.newPlot(el, fig.data, fitted(fig.layout, id), CONFIG);
      el.on('plotly_relayout', function (ev) {{
        try {{ refit(ev, id); }} catch (e) {{ console.error(e); }}
      }});
    }});
  }}
  IDS.forEach(function (id) {{
    plotOf(id).on('plotly_relayout', function (ev) {{
      try {{ refit(ev, id); }} catch (e) {{ console.error(e); }}
    }});
  }});
  document.querySelectorAll('.lookback button').forEach(function (b) {{
    b.addEventListener('click', function () {{
      // Pressing the lookback already shown redraws nothing.
      if (b.dataset.years !== String(YEARS)) {{ draw(b.dataset.years, false); }}
    }});
  }});
  // Plotly sizes a plot when it is drawn; one drawn or resized while hidden comes back
  // at the wrong width, so every plot in an element is resized when it shows again.
  // Only displayed plots: Plotly rejects a resize of a hidden one (a filtered-out
  // block inside a shown card, say), asynchronously, so a try would not catch it.
  function resizeIn(el) {{
    el.querySelectorAll('.js-plotly-plot').forEach(function (p) {{
      if (p.offsetParent === null) {{ return; }}
      Promise.resolve(Plotly.Plots.resize(p)).catch(function (e) {{ console.error(e); }});
    }});
  }}
  function setFilter(v, first) {{
    if (!Array.prototype.some.call(document.querySelectorAll('#{FILTER_ID} button'),
        function (b) {{ return b.dataset.show === v; }})) {{ v = '{SUMMARY}'; }}
    if (v === FILTER && !first) {{ return; }}
    FILTER = v;
    // The cards marked '{BOTH}' draw NAAIM and AAII, so another survey's view hides them.
    var summary = v === '{SUMMARY}';
    var shared = summary || v === '{ALL}' || v === '{NAAIM}' || v === '{AAII}';
    document.querySelectorAll('[data-survey]').forEach(function (el) {{
      var s = el.dataset.survey;
      // The summary shows what is marked for it (itself or a card it sits in).
      el.classList.toggle('off', summary ? !el.closest('[data-summary]')
        : s === '{BOTH}' ? !shared : v !== '{ALL}' && s !== v);
    }});
    document.querySelectorAll('#{FILTER_ID} button').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.dataset.show === v ? 'true' : 'false');
    }});
    // Not while it is hidden: Plotly would lay it out at no width.
    if (shared) {{ drawPrice(); }}
    // On the first call the folds are not applied yet; the page's last line draws.
    if (!first) {{ drawShown(); }}
    document.querySelectorAll('.card:not(.off):not(.folded)').forEach(resizeIn);
    if (!first) {{
      try {{ history.replaceState(null, '', summary
        ? location.pathname + location.search : '#' + v); }} catch (e) {{}}
    }}
  }}
  document.querySelectorAll('#{FILTER_ID} button').forEach(function (b) {{
    b.addEventListener('click', function () {{ setFilter(b.dataset.show, false); }});
  }});
  setFilter(location.hash ? location.hash.slice(1) : '{SUMMARY}', true);
  // A tile opens its survey's view. The click is handled here so the page does not
  // also jump to an element whose id happens to be the survey's name.
  document.querySelectorAll('#{READINGS_ID} .label a').forEach(function (a) {{
    a.addEventListener('click', function (ev) {{
      ev.preventDefault();
      setFilter(a.getAttribute('href').slice(1), false);
    }});
  }});
  // A hash typed, or followed from a link on an already open page.
  window.addEventListener('hashchange', function () {{
    setFilter(location.hash ? location.hash.slice(1) : '{SUMMARY}', false);
  }});
  // Folding. The folded cards are remembered in this browser only, and a page whose
  // storage is blocked opens with every card open.
  function savedFolds() {{
    try {{ return JSON.parse(localStorage.getItem('{FOLD_STORE_KEY}')) || []; }}
    catch (e) {{ return []; }}
  }}
  function saveFolds() {{
    try {{
      localStorage.setItem('{FOLD_STORE_KEY}', JSON.stringify(Array.prototype.map.call(
        document.querySelectorAll('.card.folded'), function (c) {{ return c.dataset.card; }})));
    }} catch (e) {{}}
  }}
  function fold(card, folded) {{
    card.classList.toggle('folded', folded);
    card.querySelector('h2 .fold').setAttribute('aria-expanded', folded ? 'false' : 'true');
    if (!folded) {{ drawShown(); resizeIn(card); }}
  }}
  var FOLDED = savedFolds();
  document.querySelectorAll('.card[data-card]').forEach(function (card) {{
    if (FOLDED.indexOf(card.dataset.card) >= 0) {{ fold(card, true); }}
    card.querySelector('h2 .fold').addEventListener('click', function () {{
      fold(card, !card.classList.contains('folded'));
      saveFolds();
    }});
  }});
  document.querySelectorAll('.switches button').forEach(function (b) {{
    b.addEventListener('click', function () {{
      if (b.getAttribute('aria-pressed') === 'true') {{ return; }}
      if (b.dataset.scale) {{ SCALE = b.dataset.scale; }}
      else if (b.dataset.bands) {{ BANDS = b.dataset.bands === 'on'; }}
      else {{ SPY = b.dataset.spy === 'on'; }}
      Array.prototype.forEach.call(b.parentNode.querySelectorAll('button'), function (o) {{
        o.setAttribute('aria-pressed', o === b ? 'true' : 'false');
      }});
      drawPrice();
    }});
  }});
  drawShown();
}})();
</script>
</body>
</html>
"""


def _card_open(title, card, survey, summary=False):
    """A card's opening tag and its title, which is the button that folds the card
    (everything under the title hides; the page's script keeps the state). `summary`
    keeps the card on the page's opening view."""
    mark = " data-summary" if summary else ""
    return (f'<section class="card" data-card="{card}" data-survey="{survey}"{mark}><h2>'
            f'<button type="button" class="fold" aria-expanded="true">'
            f'{html.escape(title)}</button></h2>\n')


def _grid_card(title, subtitle, element_id, blocks, how=None, grid_class="votes-grid",
               survey=BOTH, block_survey=None, summary=False, wide=()):
    """A card of figure blocks in the wrapping grid (`.votes-grid`, named for the first
    card that used it): one across on a phone, two from 768px, three from 1100px
    (`aaii_votes.THREE_ACROSS_MIN_PX`), or never three with `grid_class` "votes-grid
    two" (a four-block card, 2x2). `block_survey` marks blocks for the survey filter
    on a card that holds both surveys. `wide` names blocks that take a whole row."""
    block_survey = block_survey or {}

    def block(h):
        tag = f' data-survey="{block_survey[h]}"' if h in block_survey else ""
        cls = "plot wide" if h in wide else "plot"
        return f'<div class="{cls}" data-half="{h}"{tag}></div>'
    return (_card_open(title, element_id, survey, summary)
            + _sub(subtitle, how)
            + f'<div id="{element_id}" class="{grid_class}">'
            + "".join(block(h) for h in blocks)
            + '</div></section>\n')


def _percentiles_card(blocks):
    return _grid_card(percentiles_card.TITLE, percentiles_card.SUBTITLE, PERCENTILES_ID,
                      blocks, percentiles_card.HOW_TO_READ, block_survey=BLOCK_SURVEY,
                      summary=True)


def _naaim_card():
    return _grid_card(naaim_card.TITLE, naaim_card.SUBTITLE, NAAIM_ID, NAAIM_BLOCKS,
                      naaim_card.HOW_TO_READ, survey=NAAIM)


def _votes_card():
    return _grid_card(aaii_votes.TITLE, aaii_votes.SUBTITLE, VOTES_ID, VOTES_HALVES,
                      aaii_votes.HOW_TO_READ, survey=AAII)


def _allocation_card():
    # Four blocks: two across at every width from 768px (2x2), never three, which
    # would leave the fourth alone on a row.
    return _grid_card(aaii_allocation.TITLE, aaii_allocation.SUBTITLE, ALLOCATION_ID,
                      ALLOCATION_BLOCKS, aaii_allocation.HOW_TO_READ,
                      grid_class="votes-grid two", survey=AAII)


def _bofa_card():
    # Six blocks: three across from 1100px (what managers hold, then what they expect),
    # two across from 768px.
    return _grid_card(bofa_card.TITLE, bofa_card.SUBTITLE, BOFA_ID, BOFA_BLOCKS,
                      bofa_card.HOW_TO_READ, survey=BOFA)


def _stax_card():
    # Four blocks: two across from 768px (2x2), the two lists side by side.
    return _grid_card(stax_card.TITLE, stax_card.SUBTITLE, STAX_ID, STAX_BLOCKS,
                      stax_card.HOW_TO_READ, grid_class="votes-grid two", survey=SCHWAB)


def _meisler_card(blocks=MEISLER_BLOCKS):
    # Four blocks, or six with the scored pair: two across from 768px, never three.
    return _grid_card(meisler_card.TITLE, meisler_card.SUBTITLE, MEISLER_ID, blocks,
                      meisler_card.HOW_TO_READ, grid_class="votes-grid two", survey=MEISLER,
                      wide=meisler_card.WIDE_BLOCKS)


def _allocation_price_card(notes=""):
    """`notes`: the allocation survey's notes, which sit under this chart, in its card
    (they closed the page, under every other survey, until 2026-12-26)."""
    return (_card_open(aaii_allocation.PRICE_TITLE, ALLOCATION_PRICE_ID, AAII)
            + _sub(aaii_allocation.PRICE_SUBTITLE, aaii_allocation.PRICE_HOW_TO_READ)
            + f'<div id="{ALLOCATION_PRICE_ID}"><div class="plot"></div></div>{notes}</section>\n')


def _survey_filter(absent=()):
    """The switch above the tiles: Summary (the opening view), one button a survey less
    the `absent` ones, then All.
    Its buttons carry `data-show`, not `data-survey`, so the filter never hides itself."""
    buttons = "".join(
        f'<button type="button" data-show="{v}" aria-pressed="{"true" if v == SUMMARY else "false"}">'
        f'{label}</button>' for v, label in SURVEY_FILTERS if v not in absent)
    return (f'<div class="pick" id="{FILTER_ID}" role="group" aria-label="Survey">'
            f'<span>Show</span>{buttons}</div>\n')


def _say_do_card():
    return (_card_open(aaii_say_do.TITLE, SAY_DO_ID, AAII)
            + _sub(aaii_say_do.SUBTITLE, aaii_say_do.HOW_TO_READ)
            + f'<div id="{SAY_DO_ID}"><div class="plot"></div></div></section>\n')


def write(path, reads, colors, palette, **kw):
    """Render and write with LF line ends, the bytes publish_pages compares."""
    Path(path).write_text(render(reads, colors, palette, **kw), encoding="utf-8", newline="")
