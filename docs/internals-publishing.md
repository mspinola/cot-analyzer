# Publishing internals.bluemagicai.com

The Market Internals page as a site of its own, like the other monitors: one static HTML
file rendered by `src/components/market_internals_static.py` and pushed to a public
GitHub Pages repo (`mspinola/internals-dashboard`) by dbmf-tracker's
`deploy/publish_pages.py --key internals`, the publisher the DBMF, AHLT, ORR and Surveys
pages use. [surveys-publishing.md](surveys-publishing.md) is the model, and the reasons
given there (why the VPS, why one machine) hold here unchanged.

**Status: live since 2026-11-11.** The first publish went up from the Mac that day, and
the app's own `/internals` page was removed in favour of a 301 to the subdomain.

## One renderer, no computation

`src/components/market_internals_static.py` lays the page out. Every number, label and
cutoff comes from `components/market_internals.py` (which takes the FOMO zones and the
net-highs regime from `cotmetrics.indicators`), and every title, text, tile and chart
series from
`components/market_internals_view.py`.

## How it looks, and what draws the charts (since 2026-11-15)

- **The surveys page's stylesheet.** The page opens with `sentiment_static.base_css()`:
  the same tokens, header, readings tiles and cards. It follows that page's order too,
  a strip of tiles (each read's number, its word, one line of context), then cards that
  open on one sentence with the rest behind "How to read this". A change to the shared
  rules reaches both pages.
- **TradingView Lightweight Charts**, pinned (`LIGHTWEIGHT_CHARTS_VERSION`) and loaded
  from unpkg, drawing plain series embedded as JSON. Scroll and zoom are off; the
  crosshair shows the value and date under the cursor. The licence's attribution notice
  and link are in the footer, which is why the per-chart logo is off. To move to a
  newer release, change the constant, build locally and look at the page: nothing else
  pins it. The table's sparklines are inline SVG.
- **Credit appetite** (JNK against TLT, 0 to 100, npf's `credit_xray.pine`) was a
  context card from 2026-11-15 to 2026-11-20. It went when the pane dropped the gauge
  (npf #567): a stress reading was not followed by a worse month in any era tested (agi
  docs/96-98). cotmetrics removed `credit_appetite` in 0.17.0 (cotmetrics #61) and
  the rest of its credit code, `credit_divergence` included, in 0.18.0 (#63), so the
  Pine pane is now the only implementation. #58 holds the check against TradingView in
  its history.

## What it counts (since 2026-11-18)

Five HEADWINDS, on the Caruso Insights member dashboard's definitions ("Market
Conditions", compared against its page for 2026-11-17): Nasdaq plus NYSE net new highs
as a 5-day average below zero, QQQ and SPY up/down volume each below 1, JNK's 20-day EMA
falling, and XLP/QQQ above its 50-day average. Each card says what would flip it, how
many sessions it has stood, and whether it is better or worse than five sessions ago.
FOMO and the advancing share are on the page and outside the count.

Before that the page counted six "reads" on definitions restated from agi, three of
which differed from the dashboard (JNK as price under a simple average, net highs as
the Nasdaq alone on a three-day rule, and FOMO counted, washed-out as a positive).
On the day of the comparison the two pages' numbers agreed where the data did: QQQ
0.64 and 23 sessions, SPY 0.57 and 13, JNK "turns up on a close above 92.41 (now
91.93)" and 4 sessions, XLP/QQQ +15.6% against +15.5% and 25 sessions. Net new highs
could not be compared on the same day (the store was a session behind).

Under the five cards, "When the headwinds lined up" draws each headwind's state on
every session since 2008 (where JNK starts) under QQQ, and the sessions all five were
on. It is inline SVG, about 130 KB of the page. It counts occurrences and stretches and
makes no claim about what followed; none has been tested. Each row's name is a
switch: the bottom row and the shading count only the headwind rows that are on. FOMO's
extremes are a sixth row, off as the page loads and never in the count.

The QQQ panel over the rows draws like the weekly watchlist's price chart (since
2026-11-22): candles, OHLC bars or the line; the 8 and 21 EMA and the 50 and 200 SMA in
the watchlist's colours (`view.HISTORY_AVERAGES`); a volume row; and a drag along the
plots that moves the window through the history, every row together. The page embeds
QQQ's bars once (open, high, low, close to the cent, volume in thousands, about 150 KB)
and the script draws each layer the first time it is asked for, on the line's own log
scale, so a window is still only a viewBox. The averages are computed in the browser
from those closes over the whole history, not just the window. Without the script the
panel is the line it always was. Opens on candles with the averages and volume; the
choices are kept in the browser beside the window and the row switches.

## The Nasdaq and its news (since 2026-12-23)

The card under the history: QQQ's daily candles with a note at each high and low a move
of 6% or more followed, and at the other big stories between them. It opens on three
months, pans on a drag, zooms on a pinch or its buttons, and leaves the mouse wheel to
the page. It draws from the bars the history card embeds.

- **The notes are written by hand**, in `src/components/nasdaq_news.py`, and start in
  January 2026. Add one by appending to `NOTES` in date order. The build prints any turn
  that has no note yet ("QQQ low of 2027-01-14 has no news note") and any note whose
  session is no longer a turn; neither stops the publish.
- **Two kinds.** `NEWS` happened that day or the next session, and the text says which.
  `STORY` marks a turn with no headline: the note is what the market was talking about,
  it is drawn dashed, and the list says "No headline".
- **A note never says the news caused the move.** That has not been tested. Notes are in
  the page's own words and name no commentator or publisher.
- **The date under the chart is how far the news was checked**, not the last note's. The
  weekly check (Mondays, on the Mac) writes the last session it covered to
  `.local-state/cot-analyzer/news_checked.txt` on the VPS, one YYYY-MM-DD line, when
  nothing is left to add. No file, and the page says "Latest note" with that note's date.
- The labels are the card's own overlay (`nasdaq_news_card.py`), because the chart
  library's marker text does not avoid the candles or other text. Each is boxed and
  stands at least `AWAY` pixels off the candles on a stem (less on a phone, to keep as many
  names). A turn is named before
  another story; what finds no room keeps its dot, and every note is in the list below
  the chart, which also serves a reader without the script.

Outside the count the page also carries (since 2026-11-18): the VIX against VIX3M
(inverted or normal, with the VIX's percentile since 1990) and under it the MOVE index
(Treasury implied volatility, its level and percentile since 2002; marketdata's `MOVE`,
drawn only once the store holds it), and two sections. **Sentiment**
is a block per survey (NAAIM, AAII bulls minus bears, AAII stocks allocation): the
current reading over three bars, its percentile on its full history, the last three
years and the last year, which are the surveys page's own Percentiles numbers drawn
here in HTML. **Positioning** is commercials in the four equity index futures (ES, YM,
NQ, RTY) as the crowd board draws them, the commercial index on 3M, 6M, 12M and full
history with the six-week change and the 52-week path
(`tape_context.window_index_frame`, the board's rule), then each market's net position
as a percent of open interest, weekly, three years. Positioning is read against its
recent range, so no long-history percentile appears there. Positioning needs the COT store and the indexer, which the rest of the page does
not; when either part cannot be served it is left off and named in the log
(`no surveys, left out`), and the publish goes ahead.

**Sector correlation (since 2026-12-21)** is a fourth context card beside FOMO and the two
volatility cards: the average correlation of daily total returns across every pair of the
S&P 500 sector funds (`mi.SECTOR_SYMBOLS`), over 20 sessions and over 60, two years of
both, with the two-year median as a level and the 20-session reading's percentile on its
own history. A description of the tape (one macro bet, or a market of sectors), not
tested as a signal, so the badge is neutral and it is never counted. It reads the
`total` tier so a shared ex-dividend day is not read as a shared fall. A fund the store
does not hold is left out and named on the card: on the first build XLRE and XLC were
not in marketdata's registry, so the card ran on nine funds. Reproduce the number with
`mi.sector_correlation_read` over the store's closes.

The Detail section opens with a year of the counts behind the net-highs headwind
(since 2026-11-18): new highs above the line and new lows below it as daily bars, and
their net with the 5-day average the headwind reads, shaded below zero. Both exchanges
summed, the dashboard's two detail charts.

**Provisional breadth (since 2026-11-18).** marketdata holds an evening's newest
breadth bar out of the official series until a later pull confirms it, so those series
trail the prices by a session. The page reads each one spliced with its
`<SYMBOL>_PROVISIONAL` sibling (marketdata #51), so FOMO, net new highs and the
advancing share show the session just closed. A number resting on such a bar carries a
"provisional" chip, and the notes say so; it is replaced by the settled value on the
next publish after the store has it. With no sibling in the store the page is as it
was, a session behind.

## Build it locally

    PYTHONPATH=src .venv/bin/python scripts/export_internals_page.py /tmp/internals.html

with run-local.sh's environment (`MARKETDATA_STORE`, `COTDATA_STORE`,
`COTMETRICS_PARAMS`, `COT_VIZ_CONFIG`), or let the publish script resolve it and stop
short of pushing:

    scripts/publish_internals.sh --dry-run

On the Mac this reads the local mirror `~/code/marketdata_store`. Do not point it at the
Windows share.

## What refuses, and what only warns

- No read at all (the store could not be read): `export-internals: not written`, exit 1,
  and the published page stays as it was.
- Some reads missing: the page goes up with those cards saying "Awaiting data", the
  page's rule for a series not delivered yet, and the run names them on stderr (`awaiting ...`).
- A read trailing the newest by more than three days is drawn and named, on the page and
  on stderr (`trailing: ...`).

## Schedule

`server-side/publish-internals.cron`: 19:00 and 20:15 New York time, daily, in root's
crontab on the VPS. The ETF bars land after the Windows box's 17:30 equities task and the
breadth series after its two routines (about 18:30 and 19:45). 19:00 is the normal
night's publish; 20:15 is the catch-up for a night when the first breadth pull failed and
the 19:00 page went up with yesterday's breadth. Nothing here waits on Norgate: the 20:55
futures run is after both. An unchanged page pushes nothing. Log:
`/var/log/publish_internals.log`.

## The year page

`year-2026.html`, beside the internals page and linked from its news card: QQQ's year in
numbers, eight other markets, the news notes numbered on the chart, and the months.
`src/components/year_page.py` draws it as plain SVG with no script, so its "Save as
PDF" is the browser's print (landscape letter, dark). `publish_internals.sh` rebuilds it on
every run. Until the year's last session is in the store it says "So far, through ...".
ETF prices only: the futures bars are a licensed vendor's and the page is public. The
title is `NAME`; the address does not carry it, so it can change at any time. For the next
year, change `PUBLISHED` and add the new key to `routing.EXTERNAL_PAGES`.

## When data stops arriving

`scripts/check_internals_feed.py`, 20:30 daily in the same cron file, mails the operator
when the last market session is missing from the prices or the breadth series, naming the
series and what to check. One email per missed session; holidays and weekends are not
faults. It exists because on 2026-12-28 the Claude app's sign-in on the Windows box had
expired, both breadth routines were skipped, and the page went up with that day's prices
beside the breadth of the 24th. Without `--send` it only prints. `--test-email` checks the
mail setup.

## View counting

The publisher adds the view beacon (`p=internals`) and the GoatCounter tag (path
`/internals`). `routing.EXTERNAL_PAGES` allowlists the key and records it as
`/internals`, the old app page's own path, so the page's views stay on one row across
the move. (The first publish went up before the allowlist was deployed, so the views in
between were answered and dropped.)

## How it went live (2026-11-11), for the next monitor

1. The allowlist entry merged and deployed first (cot-analyzer #191).
2. Public repo `mspinola/internals-dashboard`, cloned beside the workspace.
3. Namecheap: `CNAME internals mspinola.github.io.`
4. First publish by hand from the Mac, carrying the domain:
   `scripts/publish_internals.sh --cname internals.bluemagicai.com`. Then Pages enabled
   on `main` and HTTPS enforced once the certificate was issued (minutes).
5. On the VPS:

       cd /root && git clone git@github.com:mspinola/internals-dashboard.git
       /root/trading_workspace/cot-analyzer/scripts/publish_internals.sh --dry-run
       crontab -l 2>/dev/null | cat - /root/trading_workspace/cot-analyzer/server-side/publish-internals.cron | crontab -

6. Then the links: "Market" in the monitors row (`sentiment_static.SITES` here,
   dbmf-tracker's three templates and its `tests/test_site_nav.py`), the app's Monitors
   menu entry (`_MONITOR_EXTERNAL_PAGES`), and `/internals` as a 301
   (`app_cot.internals_redirect`, admitted by `routing.EXTRA_PATHS`).
