"""The internals page's "The Nasdaq and its news" card: markup, styles and script.

QQQ's daily candles with `nasdaq_news.NOTES` on them. The chart is Lightweight Charts,
like the page's others, with panning and zooming on: a drag moves through the history, a
pinch or the - and + buttons zoom, and the mouse wheel is left to the page, which is long
and must keep scrolling under the pointer. It draws from the bars the headwinds history
card already embeds (`market_internals_static.HISTORY_ID`), so it adds only the notes.

The labels are the card's own SVG over the chart. The library's marker text does not
avoid other text or the candles, and thirty notes in a year need both.

"Full width" stretches the card from the page's column to the window, makes the chart
taller and shows the last year, so that more of the year's notes are named at once. It is
offered only where the window is wider than the column. It also opens the list of notes in
columns under the chart, and offers "Save image": a PNG of the chart as it stands with the
notes on screen written out below it. The picture is drawn here, on a canvas, from the
library's own screenshot and the overlay's shapes; nothing is fetched or sent.

Every note is also in the page as text, in the folded list under the chart. That is what
a reader without the script, or on a screen reader, gets.
"""
from __future__ import annotations

import html
from datetime import datetime

from components import nasdaq_news as news
from components import sentiment_static as surveys

CARD_ID = "news"
TITLE = "The Nasdaq and its news"
SUBTITLE = "QQQ's daily candles, with the news at its highs and lows and the other big stories in between."
HOW = (
    f"A flag marks a high or a low that QQQ moved {news.SWING:.0%} or more away from. The other stories are dots.",
    "A solid flag is news from that day or the next. A dashed one had no headline: its note is what the market "
    "was talking about at the time.",
    "A note says what was in the air, not what caused the move. Whether the news moved the price is not tested here.",
    "Drag the chart to move through the history. Zoom with the buttons or a pinch. Point at a session, or tap "
    "it, to read its note.",
    "Full width, on a wide window, stretches the chart across it and shows the past year, with every note listed "
    "below. Save image then saves the chart, and the notes it shows, as one picture.",
    "The notes are written by hand and start in January 2026. Before that the chart is price alone.",
)
#: (label, sessions; 0 is everything). Opens on the first.
WINDOWS = (("3M", 63), ("6M", 126), ("1Y", 252), ("3Y", 756), ("10Y", 2520), ("Max", 0))
HINT = "Point at a session, or tap it, to read its note."
HEIGHT = 460

_esc = html.escape


def _day(date):
    return datetime.strptime(date, "%Y-%m-%d").strftime("%b %-d, %Y")


def notes_in(history):
    """The notes on sessions the history holds, oldest first."""
    held = set(history.dates)
    return [n for n in news.NOTES if n.date in held]


def _item(note, change):
    move = "" if change is None else f' <span class="mv">{change * 100:+.1f}%</span>'.replace("-", "−")
    tag = {news.HIGH: "High", news.LOW: "Low"}.get(note.turn)
    tags = f'<span class="tg">{tag}</span>' if tag else ""
    if note.kind == news.STORY:
        tags += '<span class="tg st">No headline</span>'
    return (f'<li><button type="button" data-note="{note.date}"><time datetime="{note.date}">{_day(note.date)}</time>'
            f'{move} <b>{_esc(note.label)}</b></button>{tags}<div>{_esc(note.text)}</div></li>')


def as_of(notes, checked):
    """How far the news has been looked at, and the newest note where that is older. A
    week with nothing to add is not a week nobody looked."""
    latest = notes[-1].date
    if checked is None:
        return f"Latest note: {_day(latest)}."
    if checked <= latest:
        return f"News checked through {_day(latest)}."
    return f"News checked through {_day(checked)}. Latest note: {_day(latest)}."


def body(history, up, down, history_id, checked=None):
    """The card's pieces under its heading, or None when there is nothing to draw: no
    price bars, or no note on a session the history holds."""
    if history is None or history.bars is None:
        return None
    notes = notes_in(history)
    if not notes:
        return None
    at = {d: i for i, d in enumerate(history.dates)}
    change = {n.date: (history.price[at[n.date]] / history.price[at[n.date] - 1] - 1 if at[n.date] else None)
              for n in notes}
    payload = surveys._script_json([[n.date, n.label, n.text, n.kind, n.turn] for n in notes])
    n = len(history.dates)
    buttons = "".join(
        f'<button type="button" data-sessions="{s}" aria-pressed="{"true" if i == 0 else "false"}">{label}</button>'
        for i, (label, s) in enumerate(WINDOWS) if s < n)
    return (
        f'<div class="nwbar" hidden><div class="lookback nwin" role="group" aria-label="News chart window">'
        f'<span>Window</span>{buttons}</div>'
        '<div class="lookback nzoom" role="group" aria-label="Zoom the news chart">'
        '<button type="button" data-zoom="out" aria-label="Zoom out">−</button>'
        '<button type="button" data-zoom="in" aria-label="Zoom in">+</button></div>'
        '<div class="lookback nwide"><button type="button" data-save hidden>Save image</button>'
        '<button type="button" data-wide aria-pressed="false">Full width</button>'
        '</div></div>',
        f'<div class="nchart" id="{CARD_ID}" data-history="{history_id}" data-up="{up}" data-down="{down}" '
        f'style="height:{HEIGHT}px" role="img" aria-label="{_esc(history.price_symbol)} daily candles with the '
        'news beside the highs and lows. Every note is in the list below."></div>',
        f'<div class="nread" data-news-read aria-live="polite">{_esc(HINT)}</div>',
        f'<script type="application/json" id="{CARD_ID}-notes">{payload}</script>',
        f'<details class="nlist"><summary>All {len(notes)} notes, newest first</summary><ol>'
        + "".join(_item(x, change[x.date]) for x in reversed(notes)) + '</ol></details>',
        f'<div class="detail" data-news-asof>{as_of(notes, checked)}</div>',
    )


STYLE = """/* The Nasdaq and its news: the chart, its label overlay, and the list of notes. */
.nwbar { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 8px 0 0; }
.nwbar[hidden] { display: none; }
.nzoom button { min-width: 34px; }
/* Full width: the script sets --wide to the window's width less the page's gutters. */
.nwide { margin-left: auto; }
@media (max-width: 1259px) { .nwide { display: none; } }
.card.wide { box-sizing: border-box; width: var(--wide); margin-inline: calc((100% - var(--wide)) / 2); }
.card.wide .nlist ol { columns: 2; column-gap: 36px; }
.card.wide .nlist li { break-inside: avoid; }
.nread { margin: 8px 0 0; min-height: 2.8em; font-size: 0.85rem; line-height: 1.4; }
.nread b { color: var(--ink); font-weight: 600; }
.nchart { position: relative; width: 100%; margin-top: 8px; cursor: grab; }
.nchart:active { cursor: grabbing; }
.nchart > svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 3; overflow: hidden; }
.nchart text { font-family: var(--sans); font-size: 12px; font-weight: 600; fill: var(--ink); }
.nchart svg.small text { font-size: 11px; }
.nchart text.sm { fill: var(--ink-2); font-weight: 400; }
.nchart text.hit { fill: var(--ticker); }
.nlist { margin: 8px 0 4px; font-size: 0.82rem; }
.nlist summary { cursor: pointer; width: fit-content; color: var(--ink); }
.nlist ol { list-style: none; margin: 8px 0 0; padding: 0; }
.nlist li { padding: 7px 0; border-top: 1px solid var(--line); line-height: 1.4; }
.nlist button { background: none; border: 0; padding: 0; margin: 0; font: inherit; color: var(--ink-2); cursor: pointer; text-align: left; }
.nlist button:hover b { text-decoration: underline; }
.nlist button:focus-visible { outline: 2px solid var(--ticker); outline-offset: 2px; }
.nlist b { color: var(--ink); font-weight: 600; margin-left: 4px; }
.nlist .mv { font-family: var(--mono); font-size: 0.92em; }
.nlist .tg { font-size: 0.7rem; margin-left: 8px; padding: 0 5px; border: 1px solid var(--line); border-radius: 4px; white-space: nowrap; }
.nlist .tg.st { border-style: dashed; }
@media (max-width: 700px) { .nread { min-height: 5.6em; } .nlist button { padding: 4px 0; } }
"""

SCRIPT = """
// The Nasdaq and its news. The bars and dates are the headwinds history card's own.
(function () {
  var LC = window.LightweightCharts, el = document.getElementById('__CARD__');
  if (!LC || !el) { return; }
  var grid = document.getElementById(el.dataset.history);
  var source = document.getElementById(el.dataset.history + '-bars');
  if (!grid || !source) { return; }
  var B = JSON.parse(source.textContent), N = B.c.length;
  var NOTES = JSON.parse(document.getElementById('__CARD__-notes').textContent).map(function (n) {
    return {date: n[0], label: n[1], text: n[2], story: n[3] === 'story', turn: n[4]};
  });
  var day = Date.parse(grid.dataset.first + 'T00:00:00Z'), dates = [grid.dataset.first], at = {};
  grid.dataset.steps.split(',').forEach(function (s) {
    day += s * 864e5;
    dates.push(new Date(day).toISOString().slice(0, 10));
  });
  dates.forEach(function (d, i) { at[d] = i; });
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function said(d) { return MONTHS[+d.slice(5, 7) - 1] + ' ' + +d.slice(8) + ', ' + d.slice(0, 4); }
  var css = getComputedStyle(document.documentElement);
  function token(name) { return css.getPropertyValue(name).trim(); }
  var chart = LC.createChart(el, {
    autoSize: true,
    layout: {background: {type: 'solid', color: 'transparent'}, textColor: token('--ink-2'), fontSize: 10,
             fontFamily: getComputedStyle(document.body).fontFamily, attributionLogo: false},
    grid: {vertLines: {visible: false}, horzLines: {color: 'rgba(255,255,255,0.06)'}},
    // Room above and below the candles for the labels.
    rightPriceScale: {borderVisible: false, entireTextOnly: true, mode: LC.PriceScaleMode.Logarithmic,
                      scaleMargins: {top: 0.24, bottom: 0.24}},
    timeScale: {borderVisible: false, fixLeftEdge: true, fixRightEdge: false, rightOffset: 3, minBarSpacing: 0.05,
                tickMarkFormatter: function (time, type) {
                  var d = String(time), m = MONTHS[+d.slice(5, 7) - 1];
                  return type === LC.TickMarkType.Year ? d.slice(0, 4)
                    : type === LC.TickMarkType.Month ? m : m + ' ' + +d.slice(8);
                }},
    // A sideways drag pans and a pinch zooms; the wheel and an up-and-down swipe are the page's.
    handleScroll: {mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false},
    handleScale: {mouseWheel: false, pinch: true, axisPressedMouseMove: {time: true, price: false},
                  axisDoubleClickReset: false},
    crosshair: {mode: LC.CrosshairMode.Normal, horzLine: {visible: false, labelVisible: false}}
  });
  var series = chart.addSeries(LC.CandlestickSeries, {
    upColor: el.dataset.up, downColor: el.dataset.down, borderVisible: false,
    wickUpColor: el.dataset.up, wickDownColor: el.dataset.down, priceLineVisible: false, lastValueVisible: true});
  series.setData(dates.map(function (d, i) { return {time: d, open: B.o[i], high: B.h[i], low: B.l[i], close: B.c[i]}; }));
  var time = chart.timeScale(), read = document.querySelector('[data-news-read]');
  var NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('aria-hidden', 'true');
  el.appendChild(svg);
  function add(tag, attrs, text) {
    var node = document.createElementNS(NS, tag);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text) { node.textContent = text; }
    svg.appendChild(node);
    return node;
  }
  var pen = document.createElement('canvas').getContext('2d'), widths = {};
  function width(label) {
    if (!widths[label]) {
      pen.font = '600 ' + (small ? 11 : 12) + 'px ' + getComputedStyle(document.body).fontFamily;
      widths[label] = pen.measureText(label).width;
    }
    return widths[label];
  }
  // AWAY is the least distance from the candles to a label, so the names stand in clear space
  // on a visible stem; LINE is a label's height with the gap to the next, PAD the space at a
  // label's ends. A phone has less room, so all of them (and the type) shrink there.
  var card = el.closest('.card'), hit = null, small = null, LINE, AWAY, PAD;
  // Labels: the turns first, newest first, then the other stories, each on the nearest free
  // spot clear of the candles under it and of the labels already down: centered on its
  // marker, or to either side of it. A turn that finds no room goes to the front of the
  // line and the layout is tried again; the try that names the most turns wins. Another
  // story that finds none keeps its dot, and its note is still a tap away.
  function draw() {
    svg.textContent = '';
    var W = time.width(), H = el.clientHeight - time.height(), range = time.getVisibleLogicalRange();
    if (!range || !W) { return; }
    svg.style.width = W + 'px';
    if (small !== W < 480) { small = W < 480; widths = {}; svg.classList.toggle('small', small); }
    LINE = small ? 20 : 22; AWAY = small ? 24 : 34; PAD = small ? 4 : 6;
    var from = Math.max(0, Math.floor(range.from)), to = Math.min(N - 1, Math.ceil(range.to));
    // Full width has the room to name every story: more places to try for each, the far side
    // of the candles for the ones that are not turns, and tries from the middle out and in
    // date order. In those a crowd stacks as a staircase: each label leans back over the
    // ones already down, so the next one's line passes clear of it.
    var full = card.classList.contains('wide'), steps = full ? 24 : 10;
    var gap = W / Math.max(1, range.to - range.from), ahead = [], shapes = [];
    function yHigh(i) { return series.priceToCoordinate(B.h[i]); }
    function yLow(i) { return series.priceToCoordinate(B.l[i]); }
    var shown = NOTES.map(function (n) { return {n: n, i: at[n.date], x: time.logicalToCoordinate(at[n.date])}; })
      .filter(function (q) { return q.i >= from && q.i <= to && q.x !== null && q.x >= 0 && q.x <= W; });
    shown.forEach(function (q) {
      q.way = (q.n.turn ? q.n.turn === 'high' : B.c[q.i] >= (q.i ? B.c[q.i - 1] : B.o[q.i])) ? -1 : 1;
      q.w = width(q.n.label);
      // Centered on the marker, then to its right, then to its left; each with the edge of
      // the candles it would sit over, found once however many orders are tried.
      var lefts = [q.x - q.w / 2, q.x - 2, q.x - q.w + 2], tries = [];
      if (full) { lefts.push(q.x - q.w * 0.25, q.x - q.w * 0.75, q.x - q.w - PAD + 1, q.x + PAD - 1); }
      (full && !q.n.turn ? [q.way, -q.way] : [q.way]).forEach(function (way) {
        lefts.forEach(function (left) { tries.push([left, way]); });
      });
      q.sides = tries.map(function (t) {
        var left = t[0], way = t[1];
        left = Math.max(PAD + 1, Math.min(left, W - q.w - PAD - 1));
        var lo = Math.max(0, q.i - Math.ceil((q.x - left) / gap)), hi = Math.min(N - 1, q.i + Math.ceil((left + q.w - q.x) / gap));
        // The highest high or lowest low in the span is the only one that matters.
        var i = q.i;
        for (var k = lo; k <= hi; k++) { if (way < 0 ? B.h[k] > B.h[i] : B.l[k] < B.l[i]) { i = k; } }
        return {left: left, way: way, clear: way < 0 ? yHigh(i) : yLow(i),
                tip: (way < 0 ? yHigh(q.i) : yLow(q.i)) + way * 5};
      });
    });
    // Where one label goes, given those placed: the spot nearest its marker, or null. A spot
    // across a turn still to be placed on the same side would block that turn's line, so it
    // costs more than sliding aside.
    function spot(q, placed, toll) {
      var x = q.x, w = q.w, best = null;
      q.sides.forEach(function (side, k) {
        var left = side.left, clear = side.clear, way = side.way, tip = side.tip;
        var blocks = shown.filter(function (t) {
          return (t.n.turn || full) && t !== q && t.way === way && t.x > left - PAD && t.x < left + w + PAD
            && !placed.some(function (p) { return p.x === t.x; });
        }).length;
        for (var step = 0; step < steps; step++) {
          var mid = clear + way * (AWAY + step * LINE), cost = Math.abs(mid - tip) + (k ? 6 : 0) + (way === q.way ? 0 : 30) + toll * blocks;
          if (mid < 10 || mid > H - 10 || (best && cost >= best.cost)) { return; }
          var box = [left - PAD, mid - 10, left + w + PAD, mid + 10], y0 = Math.min(tip, mid), y1 = Math.max(tip, mid);
          // Clear of the other labels and their stems, and this stem clear of their labels.
          var busy = placed.some(function (p) {
            var b = p.box;
            return (box[0] < b[2] && b[0] < box[2] && box[1] < b[3] && b[1] < box[3])
              || (p.x > box[0] && p.x < box[2] && p.y0 < box[3] && p.y1 > box[1])
              || (x > b[0] && x < b[2] && y0 < b[3] && y1 > b[1]);
          });
          if (!busy) { best = {box: box, x: x, y0: y0, y1: y1, left: left, mid: mid, way: way, tip: tip, cost: cost}; return; }
        }
      });
      return best;
    }
    var most = -1;
    for (var round = 0; round < 16; round++) {
      var placed = [], lost = null, turnsNamed = 0, stair = full && round > 0 && round < 11;
      if (round === 1 || round === 11) { ahead = []; }
      var tried = shown.slice().sort(function (a, b) {
        if (stair) { return ahead.indexOf(b.n.date) - ahead.indexOf(a.n.date) || (round % 2 ? Math.abs(a.x - W / 2) - Math.abs(b.x - W / 2) : a.i - b.i); }
        return (b.n.date === hit) - (a.n.date === hit) || ahead.indexOf(b.n.date) - ahead.indexOf(a.n.date)
          || !!b.n.turn - !!a.n.turn || b.i - a.i;
      }).map(function (q) {
        var s = spot(q, placed, stair ? 400 : 45);
        if (s) { placed.push(s); turnsNamed += q.n.turn ? 1 : 0; } else if ((q.n.turn || full) && !lost) { lost = q.n.date; }
        return {q: q, x: q.x, tip: (s || q.sides[0]).tip, way: (s || q).way, left: s ? s.left : 0, mid: s ? s.mid : null};
      });
      if (turnsNamed * 100 + placed.length > most) { most = turnsNamed * 100 + placed.length; shapes = tried; }
      if (!lost) { break; }
      ahead = ahead.filter(function (d) { return d !== lost; }).concat(lost);
    }
    shapes.forEach(function (s) {
      var on = s.q.n.date === hit, turn = !!s.q.n.turn;
      var ink = on ? token('--ticker') : turn ? token('--ink') : token('--ink-2');
      if (s.mid !== null) {
        add('line', {x1: s.x, x2: s.x, y1: s.tip, y2: s.mid - s.way * 9, stroke: ink, 'stroke-width': 1,
                     'stroke-opacity': turn || on ? 0.9 : 0.5, 'stroke-dasharray': s.q.n.story ? '2 3' : 'none'});
      }
      add('circle', {cx: s.x, cy: s.tip, r: turn ? 3.2 : 2.6, stroke: ink, 'stroke-width': 1.4,
                     fill: s.q.n.story ? token('--surface') : ink});
      if (s.mid !== null) {
        add('rect', {x: s.left - PAD, y: s.mid - 9, width: width(s.q.n.label) + 2 * PAD, height: 18, rx: 4, fill: token('--page'),
                     stroke: ink, 'stroke-opacity': on ? 1 : turn ? 0.55 : 0.25, 'stroke-dasharray': s.q.n.story ? '3 3' : 'none'});
        add('text', {x: s.left, y: s.mid, 'dominant-baseline': 'central', 'class': on ? 'hit' : turn ? '' : 'sm'}, s.q.n.label);
      }
    });
  }
  var queued = false;
  function redraw() {
    if (queued) { return; }
    queued = true;
    requestAnimationFrame(function () { queued = false; draw(); });
  }
  // The labels are drawn inside the library's own paint, where its scales have settled. A
  // range change is announced before that, and labels drawn on it sat one step behind.
  var pane = [{renderer: function () { return {draw: draw}; }}];
  series.attachPrimitive({paneViews: function () { return pane; }});
  time.subscribeVisibleLogicalRangeChange(function () { goal = null; mark(); });
  if (document.fonts && document.fonts.ready) { document.fonts.ready.then(function () { widths = {}; redraw(); }); }

  function tell(i) {
    var d = dates[i], move = i ? (B.c[i] / B.c[i - 1] - 1) * 100 : null;
    var note = NOTES.filter(function (n) { return n.date === d; })[0];
    read.textContent = '';
    var b = document.createElement('b');
    b.textContent = said(d) + (note ? ' · ' + note.label : '');
    read.appendChild(b);
    read.appendChild(document.createTextNode('  ' + grid.dataset.symbol + ' ' + B.c[i].toFixed(2)
      + (move === null ? '' : ', ' + (move < 0 ? '−' : '+') + Math.abs(move).toFixed(1) + '%') + '. '
      + (note ? (note.story ? 'No headline that day. ' : '') + note.text : '')));
    if (hit !== (note ? d : null)) { hit = note ? d : null; redraw(); }
  }
  // A session is a few pixels wide: near a note counts as on it.
  function near(param) {
    if (!param.point || param.logical === undefined || param.logical === null) { return null; }
    var i = Math.max(0, Math.min(N - 1, Math.round(param.logical))), best = null, reach = 7;
    NOTES.forEach(function (n) {
      var x = time.logicalToCoordinate(at[n.date]);
      if (x !== null && Math.abs(x - param.point.x) <= reach) { reach = Math.abs(x - param.point.x); best = at[n.date]; }
    });
    return best === null ? i : best;
  }
  // Only for a real pointer: the library also reports a crosshair that the chart moved under.
  function follow(param) { var i = param.sourceEvent ? near(param) : null; if (i !== null) { tell(i); } }
  chart.subscribeCrosshairMove(follow);
  chart.subscribeClick(follow);

  // The time scale's range is in sessions, with a little room after the newest.
  // `goal` is a range asked for and not yet applied, so quick clicks add up.
  var ROOM = 3, goal = null, buttons = [].slice.call(document.querySelectorAll('.nwin button'));
  function view(to, sessions) {
    sessions = Math.max(15, Math.min(sessions, N));
    to = Math.min(N - 1 + ROOM, Math.max(to, sessions));
    goal = {from: to - sessions, to: to};
    time.setVisibleLogicalRange(goal);
  }
  function mark() {
    var r = time.getVisibleLogicalRange();
    if (!r) { return; }
    var len = r.to - r.from, home = Math.abs(r.to - (N - 1 + ROOM)) < 1.5;
    buttons.forEach(function (b) {
      b.setAttribute('aria-pressed', home && Math.abs((+b.dataset.sessions || N) - len) < 1.5 ? 'true' : 'false');
    });
  }
  buttons.forEach(function (b) {
    b.addEventListener('click', function () { view(N - 1 + ROOM, +b.dataset.sessions || N); });
  });
  document.querySelectorAll('.nzoom button').forEach(function (b) {
    b.addEventListener('click', function () {
      var r = goal || time.getVisibleLogicalRange();
      if (!r) { return; }
      var len = r.to - r.from, next = b.dataset.zoom === 'in' ? len / 1.6 : len * 1.6;
      // Hold the newest session if it is on screen, the middle if not.
      view(r.to >= N - 1 ? r.to : (r.from + r.to) / 2 + next / 2, next);
    });
  });
  document.querySelectorAll('.nlist button').forEach(function (b) {
    b.addEventListener('click', function () {
      var i = at[b.dataset.note], r = time.getVisibleLogicalRange(), len = r ? Math.min(r.to - r.from, 126) : 63;
      view(i + len / 2, len);
      tell(i);
      el.scrollIntoView({block: 'center'});
    });
  });
  // Full width. The chart keeps its candle width when it is resized, so the range is set
  // again after: the last year going wide, and what was on screen before going back.
  var wide = document.querySelector('[data-wide]'), root = document.documentElement, normal = el.style.height;
  var before = null, after = null, column = card.parentElement;
  var save = document.querySelector('[data-save]'), list = card.querySelector('.nlist'), listed = false;
  function fit() {
    var gutter = parseFloat(getComputedStyle(document.body).paddingLeft) || 0, room = root.clientWidth - 2 * gutter;
    if (room <= column.clientWidth) { widen(false); return; }
    card.style.setProperty('--wide', room + 'px');
    el.style.height = Math.max(parseFloat(normal), Math.min(window.innerHeight - 220, 820)) + 'px';
  }
  function widen(on) {
    if (on) { before = goal || time.getVisibleLogicalRange(); listed = list.open; }
    list.open = on || listed;
    save.hidden = !on;
    after = on ? {from: N - 1 + ROOM - Math.min(252, N), to: N - 1 + ROOM} : before;
    card.classList.toggle('wide', on);
    wide.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (on) { fit(); } else { el.style.height = normal; }
  }
  wide.addEventListener('click', function () {
    widen(!card.classList.contains('wide'));
    card.scrollIntoView({block: 'start'});
  });
  // The picture: a heading, the chart with its labels, and the notes on screen in two
  // columns, newest first, all at the screen's own pixel density or twice, whichever is finer.
  function picture() {
    var W = el.clientWidth, H = el.clientHeight, M = 24, GAP = 36, COL = (W - GAP) / 2, X = Math.max(2, window.devicePixelRatio || 1);
    var font = getComputedStyle(document.body).fontFamily, ink = token('--ink'), soft = token('--ink-2');
    // First, because it settles a range change still pending: the labels and the notes must
    // be that range's.
    var candles = chart.takeScreenshot();
    draw();
    var range = time.getVisibleLogicalRange();
    var a = Math.max(0, Math.ceil(range.from)), z = Math.min(N - 1, Math.floor(range.to));
    function set(weight, size) { pen.font = weight + ' ' + size + 'px ' + font; }
    function wrap(text) {
      var lines = [''];
      text.split(' ').forEach(function (word) {
        var line = lines[lines.length - 1], next = line ? line + ' ' + word : word;
        if (line && pen.measureText(next).width > COL) { lines.push(word); } else { lines[lines.length - 1] = next; }
      });
      return lines;
    }
    set(400, 13);
    var rows = NOTES.filter(function (n) { return at[n.date] >= a && at[n.date] <= z; }).reverse().map(function (n) {
      var i = at[n.date], move = i ? (B.c[i] / B.c[i - 1] - 1) * 100 : null, lines = wrap(n.text);
      return {n: n, lines: lines, tall: 34 + lines.length * 18, up: move >= 0,
              move: move === null ? '' : (move < 0 ? '−' : '+') + Math.abs(move).toFixed(1) + '%'};
    });
    var total = rows.reduce(function (t, r) { return t + r.tall; }, 0), left = 0, cut = 0;
    while (cut < rows.length && left < total / 2) { left += rows[cut].tall; cut++; }
    var top = M + 52, under = top + H + 20, foot = under + Math.max(left, total - left) + 16;
    var page = document.createElement('canvas');
    page.width = Math.round((W + 2 * M) * X);
    page.height = Math.round((foot + 20 + M) * X);
    var c = page.getContext('2d');
    c.scale(X, X);
    c.fillStyle = token('--surface');
    c.fillRect(0, 0, W + 2 * M, foot + 20 + M);
    c.textBaseline = 'middle';
    function say(text, x, y, color, weight, size, align) {
      c.font = weight + ' ' + size + 'px ' + font; c.fillStyle = color; c.textAlign = align || 'left';
      c.fillText(text, x, y);
      return c.measureText(text).width;
    }
    say(card.querySelector('h2').textContent, M, M + 10, ink, 600, 20);
    say(grid.dataset.symbol + ' daily, ' + said(dates[a]) + ' to ' + said(dates[z]), M, M + 34, soft, 400, 13);
    c.drawImage(candles, M, top, W, H);
    // The overlay, shape for shape.
    c.save();
    c.translate(M, top);
    [].forEach.call(svg.children, function (s) {
      function g(k) { return parseFloat(s.getAttribute(k)); }
      if (s.tagName === 'text') {
        var look = getComputedStyle(s);
        say(s.textContent, g('x'), g('y'), look.fill, look.fontWeight, parseFloat(look.fontSize));
        return;
      }
      var dash = s.getAttribute('stroke-dasharray');
      c.beginPath();
      if (s.tagName === 'line') { c.moveTo(g('x1'), g('y1')); c.lineTo(g('x2'), g('y2')); }
      else if (s.tagName === 'circle') { c.arc(g('cx'), g('cy'), g('r'), 0, 2 * Math.PI); }
      else { c.roundRect(g('x'), g('y'), g('width'), g('height'), g('rx')); }
      if (s.tagName !== 'line') { c.fillStyle = s.getAttribute('fill'); c.fill(); }
      c.setLineDash(dash && dash !== 'none' ? dash.split(' ').map(Number) : []);
      c.lineWidth = g('stroke-width') || 1;
      c.globalAlpha = isNaN(g('stroke-opacity')) ? 1 : g('stroke-opacity');
      c.strokeStyle = s.getAttribute('stroke');
      c.stroke();
      c.globalAlpha = 1;
    });
    c.restore();
    var y = under;
    rows.forEach(function (r, k) {
      if (k === cut) { y = under; }
      var x = M + (k < cut ? 0 : COL + GAP);
      c.fillStyle = token('--line');
      c.fillRect(x, y, COL, 1);
      var w = x + say(said(r.n.date), x, y + 16, soft, 400, 13) + 10;
      w += say(r.move, w, y + 16, r.up ? el.dataset.up : el.dataset.down, 400, 13) + 10;
      w += say(r.n.label, w, y + 16, ink, 600, 13) + 10;
      var tag = (r.n.turn ? (r.n.turn === 'high' ? 'High' : 'Low') : '') + (r.n.story ? (r.n.turn ? ', no headline' : 'No headline') : '');
      if (tag) { say(tag, w, y + 16, soft, 400, 11); }
      r.lines.forEach(function (line, j) { say(line, x, y + 35 + j * 18, soft, 400, 13); });
      y += r.tall;
    });
    say(card.querySelector('[data-news-asof]').textContent + ' Context, not signal.', M, foot + 10, soft, 400, 12);
    say('internals.bluemagicai.com', M + W, foot + 10, soft, 400, 12, 'right');
    return page;
  }
  // Two frames on, and only once a resize has had its range set: before that the candles
  // and the labels can be of two different sizes.
  function settled(then) {
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { if (after) { settled(then); } else { then(); } });
    });
  }
  save.addEventListener('click', function () { settled(download); });
  function download() {
    picture().toBlob(function (blob) {
      if (!blob) { read.textContent = 'The picture could not be made.'; return; }
      var a = document.createElement('a'), url = URL.createObjectURL(blob);
      a.href = url;
      a.download = 'nasdaq-news-' + dates[N - 1] + '.png';
      a.click();
      setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
      read.textContent = 'Saved ' + a.download + ' to your downloads.';
    }, 'image/png');
  }
  window.addEventListener('resize', function () {
    if (card.classList.contains('wide')) { after = after || goal || time.getVisibleLogicalRange(); fit(); }
  });
  new ResizeObserver(function () {
    requestAnimationFrame(function () {
      if (after) { var r = after; after = null; view(r.to, r.to - r.from); }
    });
  }).observe(el);
  document.querySelector('.nwbar').hidden = false;
  view(N - 1 + ROOM, +buttons[0].dataset.sessions);
})();
""".replace("__CARD__", CARD_ID)
