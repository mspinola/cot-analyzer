"""Market internals: six daily reads of the tape on one page, beside an ETF table.

The page recreates a market-overview view (the Caruso Insights layout of 2026-09-17)
from the two marketdata domains: the breadth series the Windows box pulls through
the TradingView connector (`series` domain, `docs/design/tradingview-breadth-scoping.md`)
and the ETF bars the equities task fetches nightly. Six reads, each one card:

1. FOMO: the share of Nasdaq Composite stocks above their own 5-day average, against
   the SWG zones `cotmetrics.indicators.fomo_zone` encodes.
2. Net new 52-week highs minus lows, Nasdaq and NYSE, with the three-day regime of
   `cotmetrics.indicators.net_highs_regime`.
3. Advancing against declining issues on the Nasdaq, the session's share advancing.
4. Credit: JNK against its 20-day average. Below the average is risk off.
5. Defensive rotation: XLP over QQQ against the ratio's 50-day average. The ratio
   below its average is growth leading, risk on.
6. Up/down volume: over the last 20 sessions, an ETF's volume on up-close days over
   its volume on down-close days, QQQ and SPY.

**The count is of HEADWINDS, six of them, and the definitions are Caruso's own**
(since 2026-11-18). Until then this page counted six "reads", restated from agi; the
Caruso Insights member dashboard ("Market Conditions", data through 2026-11-17) is a
more direct statement of the same measures, and three of ours differed from it. The
six, each either a headwind or not (`headwinds`):

- net new highs, the Nasdaq's and the NYSE's as TWO headwinds: each exchange's own
  daily highs minus lows, below zero. From 2026-11-18 to 2026-11-19 this page read
  ONE headwind here, both exchanges summed as a 5-day average, and called it
  Caruso's; the dashboard itself (data through 2026-11-19: Nasdaq -180, NYSE -133,
  "6 / 6") reads them apart and unsmoothed, so that was a restatement that had
  drifted and it is corrected here. Before that the page had the Nasdaq alone on a
  three-in-a-row rule;
- QQQ up/down volume below 1.00, and SPY's, as TWO headwinds (they were one read that
  needed both to agree);
- JNK's 20-day EMA falling, dividend-adjusted (this page had price under its 20-day
  simple average, which is the credit x-ray's status line and still feeds it);
- XLP/QQQ above its 50-day average (unchanged).

FOMO left the count: the dashboard files it as a tactical check on short-term extremes,
"not a trend signal", and counting a washed-out reading as a positive let a selloff
ADD to this page's tally. The advancing share was never on the dashboard and is
context now. The older reads below (1 to 6) still exist as the cards' detail.

A CREDIT APPETITE card (JNK against TLT, 0 to 100, the gauge of npf's
`credit_xray.pine`) was drawn here as context until 2026-11-20. It went when the pane
dropped it: a stress reading was not followed by a worse month in any era tested (agi
docs/96-98), so it described credit without saying anything about what came next.
cotmetrics dropped its credit code too (0.17.0, 0.18.0). JNK against its 20-day,
the part with a lead, is read 4.

**The newest breadth reading may be PROVISIONAL.** marketdata holds an evening's
newest TradingView bar out of the official series until a later pull confirms it (the
vendor revises it about one evening in four), so the official series trail the prices
by a session. Each has a `<SYMBOL>_PROVISIONAL` sibling carrying that held-back bar,
and this page reads the two spliced (`_with_provisional`): the official series, then
the provisional bar if it is newer. A read whose newest session came from a sibling is
named in `Snapshot.provisional`, and the page marks it; it is replaced by the settled
value the next time the store has it. Until 2026-11-18 the page read the official
series alone, and showed yesterday's FOMO and net new highs under today's date.

**Daily, not the board's Tuesday.** Every one of these moves session to session
(`docs/analysis/2026-09-16-fomo-weekly-sampling.md` measured why FOMO cannot be a
weekly row), so this module reads the daily frames and never goes through
`tape_context.weekly_close`.

**agi owns the design of the Caruso reads; this page owns how they are drawn.**
Four of the reads here are the exposure inputs M-106 names, and agi's `/market`
screen is the authority on what each one IS: which series, which adjustment, which
threshold. Where the two differ, agi wins and this module follows. What stays this
page's own is presentation, which is why the credit card draws a price and its
average where agi draws the gap, and why the reads sit in cards rather than a gauge
row. cot-analyzer cannot import agi (it is private, and this repo is public), so the
definitions are restated here with agi's module named beside each one; a restatement
that drifts is a defect in this file, not a difference of opinion.

**Published cutoffs where one exists, labeled inputs where none does.** The FOMO
zones and the three-day net-highs regime are cotmetrics' transcriptions of the SWG.
The advancing-share, up/down-volume and moving-average cutoffs have no source in the
rulebook (`agi/rules/agi_rules.yaml` has no rule for any of the three, checked
2026-09-17); they are module constants named as this page's own, and a label built
from them is a restated cutoff, not a verdict. Context, not signal: nothing here has
been through the evaluation ladder or crucible, and there is no composite number,
only a count of reads on each side.

**Data arrives on its own schedule.** A symbol the store does not hold yet (the
series domain before the box's routine has delivered, DIA / USO / JNK / IBIT before
the equities task has fetched them) yields no card and is named as awaiting data,
never a blank card and never an error. The tape_context rule.
"""

from dataclasses import dataclass
from typing import Optional

import cotmetrics.constants as const
import cotmetrics.utils as utils
import numpy as np
import pandas as pd
from cotmetrics import indicators

from components import sentiment

# ── what is read ──────────────────────────────────────────────────────────────

FOMO_SYMBOL = "NASDAQ_FOMO_5D"
# Exchange -> (new highs, new lows), both legs kept: the legs are read apart.
NET_HIGHS_SYMBOLS = (
    ("Nasdaq", "NASDAQ_NH52W", "NASDAQ_NL52W"),
    ("NYSE", "NYSE_NH52W", "NYSE_NL52W"),
)
ADVANCING_SYMBOL, DECLINING_SYMBOL = "NASDAQ_ADV", "NASDAQ_DEC"
#: NYSE issues advancing and declining: their sum is the issues traded, the
#: denominator of the new-lows share. Unchanged issues are not in the store, so the
#: sum runs a few percent short of the true count and the share reads slightly high.
NYSE_ADVANCING, NYSE_DECLINING = "NYSE_ADV", "NYSE_DEC"
#: Each exchange's (advancing, declining) issues: the denominator of its share.
ISSUES_SYMBOLS = {"Nasdaq": (ADVANCING_SYMBOL, DECLINING_SYMBOL),
                  "NYSE": (NYSE_ADVANCING, NYSE_DECLINING)}
#: The line Caruso cites from Larry Williams and Ralph Vince: NYSE new lows at 4% or
#: more of issues. Drawn on both net-highs cards as context, never a headwind; the
#: study was of the NYSE, so on the Nasdaq card it is a reference, not its finding.
#: Measured on the store since 2006: at or over it on 7.8% of NYSE sessions and 8.7%
#: of Nasdaq sessions, so the line marks the same rough tail on both.
LOWS_SHARE_LINE = 4.0
# The credit leg on the TOTAL tier, and this is not a preference. JNK distributes
# about 6.7% a year in monthly instalments of roughly 0.56% of its price, so every
# ex-dividend date puts a notch in the raw price that has nothing to do with credit
# conditions, and a 20-day average test reads that notch as a breakdown. Measured on
# this store: over the last year the raw and adjusted series disagree on the
# above/below verdict on 24.6% of sessions, and over two years the disagreement is
# 98 sessions of raw-says-risk-off against 0 the other way, because a recurring
# downward notch can only push the price under its average. Caruso states the
# adjustment as a condition of the read ("if you don't adjust for dividends it looks
# very different"), and agi's `jnk_leg` preserves the worked example where the raw
# series inverted the July 2026 conclusion. JNK has never made a capital-gains
# distribution, so the total tier IS the dividend-adjusted series.
#
# This file previously read the split tier, on the reasoning that a total-return
# series "would put the monthly distribution into both" the price and the average.
# That is wrong: the notch is a discontinuity in the price which the trailing
# average smooths over 20 sessions, so it opens a gap rather than cancelling.
CREDIT_SYMBOL, CREDIT_TIER, CREDIT_AVERAGE = "JNK", "total", 20
# The ratio on the total tier, the tape_context rule: XLP distributes ~2.5%/yr
# against QQQ's <1%, so a split-tier ratio drifts in QQQ's favor.
ROTATION_NUMER, ROTATION_DENOM, ROTATION_TIER, ROTATION_AVERAGE = "XLP", "QQQ", "total", 50
# Up/down volume and the asset table stay on the split tier: an up session is a
# close above the prior close, and the classification is what a reader would see on
# a chart. Checked rather than assumed, since the credit leg above turned on exactly
# this question: over the last two years an ex-dividend notch flips the up/down
# classification on 0 of QQQ's sessions and 1 of SPY's, against 98 verdict flips on
# JNK. The difference is the distribution rate, under 1% a year here against 6.7%.
UPDOWN_SYMBOLS, UPDOWN_SESSIONS = ("QQQ", "SPY"), 20
ASSET_SYMBOLS = ("QQQ", "SPY", "DIA", "IWM", "USO", "GLD", "TLT", "JNK", "IBIT")
ASSET_TIER = "split"
# Sessions drawn: a quarter for the price paths. The FOMO chart is a YEAR, agi's
# zoom on the same gauge: a month shows the last wiggle, and the zone visits this
# read exists to locate are only legible against a year of them.
PATH_SESSIONS = 63
FOMO_PATH_SESSIONS = 252

# ── this page's own cutoffs (no rulebook source; see the module docstring) ─────

#: Share of issues advancing that reads as a broad advance, and its mirror.
ADVANCE_BROAD, ADVANCE_WEAK = 0.60, 0.40
#: Where up/down volume turns from net buying to net selling. ONE, and it is not
#: this page's to tune: agi's `updown_volume` calls it "the ratio's own definition"
#: rather than a threshold, since the ratio is up volume over down volume and one
#: is the level where they balance. This module previously carried an invented dead
#: zone from 0.95 to 1.05, which made a ratio of 1.02 read "Balanced" here and "net
#: buying" there for the same session.
UPDOWN_CENTRE = 1.0
#: Emphasis only, and this page's own: how far past the centre reads as heavy. The
#: pair is symmetric in log terms (1.5 and 1/1.5) and moves no verdict.
UPDOWN_HEAVY_ACCUMULATION, UPDOWN_HEAVY_DISTRIBUTION = 1.5, 1 / 1.5

# ── the six headwinds (the Caruso dashboard's definitions; see the docstring) ──

#: The level under which an exchange's daily net new highs is a headwind, and the
#: sessions of the average the year-of-counts chart draws over the daily bars. The
#: average is a line for the eye only: no headwind reads it (one did until 2026-11-19).
NET_HIGHS_AVERAGE, NET_HIGHS_LEVEL = 5, 0.0
#: JNK's average for the headwind: an EMA whose DIRECTION is the read.
CREDIT_EMA_SPAN = 20
#: "Better / worse vs 5d": the comparison every headwind card carries.
COMPARE_SESSIONS = 5
#: Card and history-row order: breadth and credit on the first row of cards, volume
#: and rotation on the second, so QQQ's and SPY's up/down volume sit side by side.
HEADWIND_KEYS = ("nasdaq_net_highs", "nyse_net_highs", "credit", "qqq_updown",
                 "spy_updown", "rotation")


def net_highs_key(exchange):
    """The headwind key of an exchange's net new highs: "nasdaq_net_highs"."""
    return f"{exchange.lower()}_net_highs"
#: The price line over the history strips. QQQ, not the Nasdaq Composite the dashboard
#: draws: the store holds no index series, and QQQ is the Nasdaq this page already reads.
HISTORY_PRICE_SYMBOL = "QQQ"

# ── context beside the count: volatility and positioning ──────────────────────

#: Volatility: the VIX, its three-month counterpart, and the Nasdaq's own index. The
#: read is the TERM STRUCTURE, not a level cutoff: the front month above the
#: three-month is the market paying more for protection now than later, which is the
#: stress shape. No level is called high or low here; the VIX's percentile on its own
#: history says how unusual it is and stops there.
VOLATILITY_SYMBOL, VOLATILITY_TERM_SYMBOL, VOLATILITY_NASDAQ_SYMBOL = "VIX", "VIX3M", "VXN"
VOLATILITY_PATH_SESSIONS = 252
#: Rates volatility beside it: the ICE BofA MOVE index, implied volatility of
#: Treasuries. Its own level and its own percentile, on its own scale (it runs about
#: four times the VIX), and optional: the card draws without it.
VOLATILITY_BOND_SYMBOL = "MOVE"
#: Equity index futures positioning, weekly: (symbol, the indexer's market name), the
#: crowd board's EQUITIES rows in its order. The reading is the board's own, the
#: COMMERCIAL INDEX over four lookbacks (`tape_context.window_index_frame`, on the
#: default model's basis), so this page and the app's landing page print one set of
#: numbers. Positioning is read against its recent range, which is why the row leads
#: with three months and ends on the full history, and why no percentile of forty
#: years appears here.
#: The two the page's reads are about (SPY and QQQ), shown open.
EQUITY_MARKETS = (("ES", "S&P 500"), ("NQ", "Nasdaq"))
#: The other two of the crowd board's equity rows, read the same way and drawn in a
#: closed fold under ES and NQ. They were dropped on 2026-11-18 as more than the page
#: needs, and came back folded on 2026-11-20 so they are there without the clutter.
EQUITY_MARKETS_FOLDED = (("YM", "DOW"), ("RTY", "Russell"))
#: Weeks of commercials' net the time series draws: three years.
POSITIONING_SERIES_WEEKS = 156
#: Weeks of the 12-month index the sparkline draws, the board's.
POSITIONING_PATH_WEEKS = 52

# ── market anomalies: days a usual relationship did not hold ──────────────────
#
# The Caruso dashboard's three, "to be aware of, not counted as a headwind". Each
# pair's daily close-to-close changes are compared session by session; a day the
# pair broke its usual pattern is an anomaly, flagged red (the pressure side) or
# green (the relief side). An unchanged close is neither up nor down, so it can
# flag nothing. Context only: never in the count, and nothing here has been tested.
#
# (key, title, (symbol, tier, label) for the first leg, the same for the second).
# The JNK/TLT pair is dividend-adjusted, as the dashboard states (each payout notches
# a raw close down, which would read as a down day); the others are as traded.
ANOMALY_PAIRS = (
    ("vix_spy", "VIX vs. SPY", ("SPY", "split", "SPY"), ("VIX", None, "VIX")),
    ("jnk_tlt", "JNK vs. TLT", ("JNK", "total", "JNK adj."), ("TLT", "total", "TLT adj.")),
    ("xlp_qqq", "XLP vs. QQQ", ("QQQ", "split", "QQQ"), ("XLP", "split", "XLP")),
)
#: Sessions each anomaly strip shows and counts.
ANOMALY_SESSIONS = 20
RED, GREEN = "red", "green"


def anomaly_flags(key, first, second):
    """Each session's flag for a pair, from the two legs' daily changes: RED, GREEN or
    None. `first` and `second` are aligned change series, in ANOMALY_PAIRS order.

    - vix_spy: SPY and the VIX close the same way. Both up is red (the VIX rising
      with the market), both down green (the VIX easing as the market falls).
    - jnk_tlt: junk and Treasuries close opposite ways. TLT up with JNK down is red
      (a run to safety out of credit), TLT down with JNK up green.
    - xlp_qqq: on a day both rise, XLP up more than QQQ is red (defense favoured on
      an up day); on a day both fall, QQQ down less than XLP is green.
    """
    up_a, down_a, up_b, down_b = first > 0, first < 0, second > 0, second < 0
    if key == "vix_spy":
        red, green = up_a & up_b, down_a & down_b
    elif key == "jnk_tlt":
        red, green = up_b & down_a, down_b & up_a
    elif key == "xlp_qqq":
        red, green = up_a & up_b & (second > first), down_a & down_b & (first > second)
    else:
        raise ValueError(f"no anomaly rule for {key!r}")
    return pd.Series(np.where(red, RED, np.where(green, GREEN, None)), index=first.index)


POSITIVE, NEGATIVE, NEUTRAL = "positive", "negative", "neutral"

FOMO_LABELS = {
    "exhaustion": "Stretched",
    "neutral": "Middle ground",
    "fear": "Washed out",
    "recovery": "Recovering",
    None: "Between zones",
}
# Washed out and recovering count as positive: the SWG reads fear as the buyable
# end and exhaustion as the end to sell into, the contrarian orientation of the
# crowd board. Neutral and the unnamed gaps offer no edge either way.
FOMO_VERDICTS = {
    "exhaustion": NEGATIVE,
    "neutral": NEUTRAL,
    "fear": POSITIVE,
    "recovery": POSITIVE,
    None: NEUTRAL,
}




# ── the reads ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FomoRead:
    value: float
    change: float          # on the day
    zone: Optional[str]    # cotmetrics' zone key
    label: str
    verdict: str
    path: tuple            # (date strings, values), the last month
    date: str
    #: The newest session's (open, high, low, close), when the store holds the bar's
    #: range: how far the share swung within the day, the dashboard's "Today" line.
    bar: Optional[tuple] = None


@dataclass(frozen=True)
class NetHighsRead:
    exchange: str
    highs: int
    lows: int
    net: int
    last_three: tuple      # signs of the last three sessions, oldest first: -1, 0, 1
    streak: int            # consecutive sessions of the current sign, signed
    regime: Optional[str]  # "up", "down", None
    label: str
    verdict: str
    date: str


@dataclass(frozen=True)
class LowsShare:
    """An exchange's new 52-week lows as a percent of issues traded (advancing plus
    declining)."""
    exchange: str
    value: float           # percent
    lows: int
    traded: int
    above_last_year: int   # sessions at or above LOWS_SHARE_LINE in the last 252
    path: tuple            # (date strings, percents), the quarter the cards draw
    date: str


@dataclass(frozen=True)
class AdvanceDeclineRead:
    advancing: int
    declining: int
    share: float           # advancing / (advancing + declining)
    label: str
    verdict: str
    date: str


@dataclass(frozen=True)
class TrendRead:
    """A series against its own moving average: a price (credit) or a ratio."""
    key: str
    symbol: str
    value: float
    average: float
    average_sessions: int
    rising: bool           # the average, against its prior session
    above: bool            # the value against the average
    change: float          # the value's day change, as a fraction
    gap: float             # (value - average) / average
    label: str
    verdict: str
    path: tuple            # (date strings, values, averages), the last quarter
    date: str


@dataclass(frozen=True)
class Headwind:
    """One of the six trend measures: a headwind today or not, how far from flipping,
    for how long, and whether it is better or worse than five sessions ago."""
    key: str
    title: str             # "Nasdaq net new highs"
    subtitle: str          # "New highs minus new lows · daily"
    display: str           # the value as the card prints it: "-131", "0.64", "Falling"
    on: bool               # a headwind today
    flip: str              # what turns it: "Flips at 0 · needs +131"
    streak: int            # sessions in today's state, today included
    versus: Optional[str]  # "better", "worse" or None against COMPARE_SESSIONS ago
    path: tuple            # (date strings, values, second line or None), a quarter
    level: Optional[float]  # the horizontal line a single-series chart turns on
    date: str


@dataclass(frozen=True)
class BondVolatility:
    """Context: the MOVE index, Treasury implied volatility. Never counted."""
    value: float
    change: float           # on the day, points
    rank: tuple             # (percentile 1-100, word, first year) of its own history
    path: tuple             # (date strings, values), the last year
    date: str


#: Sector correlation: the eleven S&P 500 sector funds. How closely they move together
#: is a description of the tape (one macro bet, or a market of sectors), never a
#: headwind. Total-return closes, so a shared ex-dividend day is not read as a shared
#: fall. A fund the store does not hold yet is left out and named on the card.
SECTOR_SYMBOLS = (("XLK", "Technology"), ("XLF", "Financials"), ("XLV", "Health care"),
                  ("XLY", "Consumer discretionary"), ("XLP", "Consumer staples"),
                  ("XLE", "Energy"), ("XLI", "Industrials"), ("XLB", "Materials"),
                  ("XLU", "Utilities"), ("XLRE", "Real estate"),
                  ("XLC", "Communication services"))
SECTOR_TIER = "total"
SECTOR_FAST_SESSIONS = 20
SECTOR_SLOW_SESSIONS = 60
SECTOR_PATH_SESSIONS = 504
#: Fewer funds than this is not a read of "the sectors".
SECTOR_MIN_FUNDS = 6


@dataclass(frozen=True)
class SectorCorrelation:
    """Context: the average pairwise correlation of the sector funds' daily returns.
    Never counted."""
    value: float            # the 20-session average, newest session
    change: float           # against COMPARE_SESSIONS ago
    slow: Optional[float]   # the 60-session average, newest session
    median: float           # of the 20-session line over the path (two years)
    rank: tuple             # (percentile 1-100, word, first year) of its own history
    funds: tuple            # the symbols read
    missing: tuple          # SECTOR_SYMBOLS the store could not serve
    path: tuple             # (date strings, 20-session values, 60-session values)
    date: str


@dataclass(frozen=True)
class BreadthHistory:
    """A year of the counts behind the two net-highs headwinds, both exchanges summed."""
    dates: tuple           # date strings
    highs: tuple           # new 52-week highs, Nasdaq + NYSE
    lows: tuple            # new 52-week lows, Nasdaq + NYSE
    net: tuple             # highs minus lows, daily
    average: tuple         # a 5-day average of `net`, for the eye; None before it fills


@dataclass(frozen=True)
class VolatilityRead:
    """Context: the VIX against its three-month counterpart. Never counted."""
    value: float            # VIX close
    change: float           # on the day, points
    term: float             # VIX3M close
    ratio: float            # VIX / VIX3M
    inverted: bool          # the front above the three-month
    streak: int             # sessions in today's shape
    rank: tuple             # (percentile 1-100, word, first year) of the VIX's history
    nasdaq: Optional[float]  # VXN close, when the store has it
    bonds: Optional[BondVolatility]   # the MOVE index, when the store has it
    path: tuple             # (date strings, VIX, VIX3M), the last year
    date: str


@dataclass(frozen=True)
class EquityPositioning:
    """Context: one index future's commercials, as the crowd board reads them."""
    symbol: str             # "ES"
    name: str               # "S&P 500"
    windows: tuple          # the commercial index on board_traces.WINDOW_LABELS; None unfilled
    move: Optional[float]   # the 12-month index's change over const.MOMENTUM_PERIOD weeks
    path: tuple             # the 12-month index, the last year, oldest first
    start: Optional[str]    # first report date
    value: float            # commercials' net, contracts, newest week
    series: tuple           # (date strings, commercials' net in contracts), three years
    date: str               # the newest report's date
    others: tuple = ()      # (large specs' net, small specs' net) on the series' dates


@dataclass(frozen=True)
class AnomalyRead:
    """One pair's last ANOMALY_SESSIONS: each leg's daily change and the session's flag."""
    key: str
    title: str
    labels: tuple          # (first leg, second leg), as the card names them
    changes: tuple         # today's (first, second) daily changes, fractions
    flag: Optional[str]    # today's: RED, GREEN or None
    sessions: tuple        # ((date, first change, second change, flag), ...), oldest first
    red: int               # red sessions among `sessions`
    green: int
    date: str


@dataclass(frozen=True)
class UpDownRead:
    symbol: str
    ratio: float
    up_days: int
    down_days: int
    label: str
    verdict: str
    date: str


@dataclass(frozen=True)
class AssetRow:
    symbol: str
    last: float
    day_change: float      # fraction
    quarter_change: float  # fraction, first to last of the path
    path: tuple            # closes, the last quarter
    date: str


@dataclass(frozen=True)
class Snapshot:
    fomo: Optional[FomoRead]
    net_highs: tuple
    advance_decline: Optional[AdvanceDeclineRead]
    credit: Optional[TrendRead]
    rotation: Optional[TrendRead]
    updown: tuple
    assets: tuple
    headwinds: tuple       # the Headwinds the store could serve, in HEADWIND_KEYS order
    history: Optional["HeadwindHistory"]   # the strips; None unless all six are served
    volatility: Optional[VolatilityRead]
    breadth: Optional[BreadthHistory]
    awaiting: tuple        # symbols the store could not serve
    date: Optional[str]    # the newest session across the reads
    #: The market anomalies the store could serve, in ANOMALY_PAIRS order.
    anomalies: tuple = ()
    #: How closely the sector funds move together; context, never counted.
    sectors: Optional[SectorCorrelation] = None
    #: Each exchange's LowsShare, in NET_HIGHS_SYMBOLS order; context, never counted.
    lows_shares: tuple = ()
    #: The reads whose newest session is a provisional bar, by key: "fomo",
    #: "net_highs" (the year of counts), an exchange's headwind key for its headwind,
    #: an exchange's name for its row, "advance_decline". Empty when every breadth
    #: series has settled.
    provisional: tuple = ()


# ── store access (stood in for by tests) ──────────────────────────────────────

def _get_bars(symbol, tier=None):
    import marketdata
    return marketdata.get_bars(symbol) if tier is None else marketdata.get_bars(symbol, tier)


PROVISIONAL_SUFFIX = "_PROVISIONAL"


def _with_provisional(get_bars, symbol):
    """`(closes, provisional date or None)` for a breadth series: the official closes
    with the sibling's bar appended when it is newer than the official end. A sibling
    the store does not hold, or an empty one, is no provisional bar and no warning: it
    is empty by design whenever the newest session has settled."""
    official = _closes(get_bars, symbol)
    try:
        frame = get_bars(symbol + PROVISIONAL_SUFFIX)
    except Exception:  # noqa: BLE001 -- not built yet, unset store
        frame = None
    if frame is None or frame.empty or "Close" not in frame:
        return official, None
    held = frame["Close"].astype(float).dropna().sort_index()
    if official is not None:
        held = held[held.index > official.index[-1]]
    if held.empty:
        return official, None
    spliced = held if official is None else pd.concat([official, held])
    return spliced, _stamp_of(held.index)


def _dates(index):
    return tuple(d.strftime("%Y-%m-%d") for d in index)


def _stamp_of(index):
    return index[-1].strftime("%Y-%m-%d")


def _quiet_closes(get_bars, symbol, tier=None):
    """`_closes` for a context read: None on any miss, with no warning raised."""
    try:
        return _closes(get_bars, symbol, tier)
    except Exception:  # noqa: BLE001
        return None


def _closes(get_bars, symbol, tier=None):
    """The daily Close series, float, in session order, or None if unreadable."""
    try:
        frame = get_bars(symbol, tier) if tier else get_bars(symbol)
    except Exception as e:  # noqa: BLE001 -- absent symbol, unset store, stale checkout
        utils.cot_logger.warning(f"market internals: no bars for {symbol}: {e}")
        return None
    if frame is None or frame.empty or "Close" not in frame:
        return None
    s = frame["Close"].astype(float).dropna().sort_index()
    return s if len(s) else None


# ── each read, pure over the series it is given ───────────────────────────────

def _sign(x):
    return 0 if x == 0 else (1 if x > 0 else -1)


def signed_streak(net):
    """How many sessions, ending at the last, share the last session's sign:
    +8 for eight positive nets, -3 for three negative. A zero ends the run and a
    last session at zero is a streak of zero."""
    values = [int(v) for v in net]
    if not values:
        return 0
    last = _sign(values[-1])
    if last == 0:
        return 0
    n = 0
    for v in reversed(values):
        if _sign(v) != last:
            break
        n += 1
    return n * last


def _fomo_bar(get_bars, date):
    """FOMO's (open, high, low, close) on `date`, from the provisional sibling when that
    is the session's source, else the official series; None when neither holds it."""
    for symbol in (FOMO_SYMBOL + PROVISIONAL_SUFFIX, FOMO_SYMBOL):
        try:
            frame = get_bars(symbol)
        except Exception:  # noqa: BLE001
            continue
        if frame is None or frame.empty or not {"Open", "High", "Low", "Close"} <= set(frame):
            continue
        frame = frame.copy()
        frame.index = pd.DatetimeIndex(frame.index)
        row = frame[frame.index.strftime("%Y-%m-%d") == date]
        if not row.empty:
            r = row.iloc[-1]
            return tuple(float(r[c]) for c in ("Open", "High", "Low", "Close"))
    return None


def fomo_read(series, bar=None):
    if series is None or len(series) < 2:
        return None
    zones = indicators.fomo_zones(series)
    zone = zones.iloc[-1]
    path = series.tail(FOMO_PATH_SESSIONS)
    return FomoRead(
        value=float(series.iloc[-1]),
        change=float(series.iloc[-1] - series.iloc[-2]),
        zone=zone,
        label=FOMO_LABELS[zone],
        verdict=FOMO_VERDICTS[zone],
        path=(_dates(path.index), tuple(float(v) for v in path)),
        date=_stamp_of(series.index),
        bar=bar,
    )


def net_highs_read(exchange, highs, lows):
    if highs is None or lows is None:
        return None
    net = (highs - lows).dropna()
    if len(net) < indicators.NET_HIGHS_CONFIRM_DAYS:
        return None
    regime = indicators.net_highs_regime(net).iloc[-1]
    streak = signed_streak(net)
    if regime == "up":
        label, verdict = f"Positive {streak} consecutive days", POSITIVE
    elif regime == "down":
        label, verdict = f"Negative {-streak} consecutive days", NEGATIVE
    else:
        label, verdict = "Mixed", NEUTRAL
    last = net.index[-1]
    return NetHighsRead(
        exchange=exchange,
        highs=int(highs.loc[last]),
        lows=int(lows.loc[last]),
        net=int(net.iloc[-1]),
        last_three=tuple(_sign(v) for v in net.tail(3)),
        streak=streak,
        regime=regime,
        label=label,
        verdict=verdict,
        date=_stamp_of(net.index),
    )


def advance_decline_read(advancing, declining):
    if advancing is None or declining is None:
        return None
    both = pd.concat([advancing, declining], axis=1, join="inner").dropna()
    if both.empty:
        return None
    adv, dec = (int(v) for v in both.iloc[-1])
    if adv + dec == 0:
        return None
    share = adv / (adv + dec)
    if share >= ADVANCE_BROAD:
        label, verdict = "Broad advance", POSITIVE
    elif share <= ADVANCE_WEAK:
        label, verdict = "Broad decline", NEGATIVE
    else:
        label, verdict = "Mixed", NEUTRAL
    return AdvanceDeclineRead(adv, dec, share, label, verdict, _stamp_of(both.index))


def trend_read(key, symbol, series, sessions, risk_on_above):
    """`series` against its `sessions`-day simple average. `risk_on_above` says
    which side is risk on: a credit price above its average is, a defensive
    ratio above its average is not."""
    if series is None or len(series) < sessions + 1:
        return None
    average = series.rolling(sessions).mean()
    value, avg = float(series.iloc[-1]), float(average.iloc[-1])
    above = value > avg
    risk_on = above if risk_on_above else not above
    tail = series.tail(PATH_SESSIONS)
    return TrendRead(
        key=key,
        symbol=symbol,
        value=value,
        average=avg,
        average_sessions=sessions,
        rising=bool(average.iloc[-1] > average.iloc[-2]),
        above=above,
        change=float(series.iloc[-1] / series.iloc[-2] - 1),
        gap=(value - avg) / avg,
        label="Risk on" if risk_on else "Risk off",
        verdict=POSITIVE if risk_on else NEGATIVE,
        path=(_dates(tail.index),
              tuple(float(v) for v in tail),
              tuple(None if v != v else float(v) for v in average.tail(PATH_SESSIONS))),
        date=_stamp_of(series.index),
    )


# ── the headwinds ─────────────────────────────────────────────────────────────

def _run_length(flags):
    """Sessions, ending at the last, that share the last session's state."""
    values = [bool(v) for v in flags]
    n = 0
    for v in reversed(values):
        if v != values[-1]:
            break
        n += 1
    return n


def _versus(series, higher_is_better):
    """The last value against COMPARE_SESSIONS ago: "better", "worse", or None when
    there is no such session or nothing moved."""
    if len(series) <= COMPARE_SESSIONS:
        return None
    now, then = float(series.iloc[-1]), float(series.iloc[-1 - COMPARE_SESSIONS])
    if now == then or now != now or then != then:
        return None
    return "better" if (now > then) == higher_is_better else "worse"


def _headwind(key, title, subtitle, display, flags, flip, versus, line, second=None,
              level=None):
    tail = line.tail(PATH_SESSIONS)
    other = None if second is None else tuple(
        None if v != v else float(v) for v in second.reindex(tail.index))
    return Headwind(key=key, title=title, subtitle=subtitle, display=display,
                    on=bool(flags.iloc[-1]), flip=flip, streak=_run_length(flags),
                    versus=versus,
                    path=(_dates(tail.index), tuple(float(v) for v in tail), other),
                    level=level, date=_stamp_of(line.index))


def _needs(value, fmt):
    return ("+" if value >= 0 else "") + format(value, fmt)


def _net_highs_average(pairs):
    if not pairs or any(h is None or lo is None for h, lo in pairs):
        return None
    net = sum((h - lo) for h, lo in pairs).dropna()
    return net.rolling(NET_HIGHS_AVERAGE).mean().dropna()


def _credit_ema(series):
    return series.ewm(span=CREDIT_EMA_SPAN, adjust=False).mean()


def _rotation_gap(ratio):
    return ((ratio / ratio.rolling(ROTATION_AVERAGE).mean() - 1) * 100).dropna()


#: Sessions the detail charts draw: a year, the dashboard's.
BREADTH_HISTORY_SESSIONS = 252


def breadth_history(pairs):
    """The daily highs and lows behind the two net-highs headwinds, summed across the
    exchanges on their shared sessions, with the net and its 5-day average
    (`_net_highs_average`, a smoothing line and no headwind's read). None unless every
    leg is served: half a sum is a different number."""
    if not pairs or any(h is None or lo is None for h, lo in pairs):
        return None
    table = pd.concat([pd.concat([h for h, _ in pairs], axis=1, join="inner").sum(axis=1),
                       pd.concat([lo for _, lo in pairs], axis=1, join="inner").sum(axis=1)],
                      axis=1, join="inner", keys=["highs", "lows"]).dropna()
    if table.empty:
        return None
    average = _net_highs_average(pairs).reindex(table.index)
    tail = table.tail(BREADTH_HISTORY_SESSIONS)
    return BreadthHistory(
        dates=_dates(tail.index),
        highs=tuple(float(v) for v in tail["highs"]),
        lows=tuple(float(v) for v in tail["lows"]),
        net=tuple(float(v) for v in tail["highs"] - tail["lows"]),
        average=tuple(None if v != v else float(v) for v in average.reindex(tail.index)),
    )


def _net_highs_daily(highs, lows):
    """One exchange's daily highs minus lows on the sessions both legs were read."""
    if highs is None or lows is None:
        return None
    return (highs - lows).dropna()


def headwind_flags(legs, frames, credit, ratio):
    """Each headwind's on/off at every session it can be read, keyed as HEADWIND_KEYS:
    the SAME expressions the cards read their last value from, so the history strip and
    today's card cannot disagree. A headwind the store cannot serve is absent. `legs`
    is {exchange: (highs, lows)}."""
    out = {}
    for exchange, (highs, lows) in legs.items():
        net = _net_highs_daily(highs, lows)
        if net is not None and len(net):
            out[net_highs_key(exchange)] = net < NET_HIGHS_LEVEL
    for symbol, frame in frames.items():
        if frame is not None and not frame.empty and "Volume" in frame:
            series = updown_ratio_series(frame)
            if len(series):
                out[f"{symbol.lower()}_updown"] = series < UPDOWN_CENTRE
    if credit is not None and len(credit) > CREDIT_EMA_SPAN + 1:
        # The seed sessions are the EMA settling, not a direction: read from the span on.
        out["credit"] = (_credit_ema(credit).diff() < 0).iloc[CREDIT_EMA_SPAN:]
    if ratio is not None and len(ratio) > ROTATION_AVERAGE:
        out["rotation"] = _rotation_gap(ratio) > 0
    return out


#: The history's row labels: each headwind as the condition that turns it on.
HEADWIND_CONDITIONS = {
    "nasdaq_net_highs": "Nasdaq net new highs below 0",
    "nyse_net_highs": "NYSE net new highs below 0",
    "qqq_updown": "QQQ up/down volume below 1",
    "spy_updown": "SPY up/down volume below 1",
    "credit": f"{CREDIT_SYMBOL} {CREDIT_EMA_SPAN} EMA falling",
    "rotation": f"{ROTATION_NUMER}/{ROTATION_DENOM} above its {ROTATION_AVERAGE}-day",
}
#: Sessions of quiet that end a stretch of all-on days: about a month. A stretch is a
#: run of all-on sessions with no gap longer than this, so one selloff that flickers
#: counts once rather than once per flicker.
STRETCH_GAP_SESSIONS = 21


@dataclass(frozen=True)
class HeadwindHistory:
    """Every session ALL the headwinds can be read on, from the first to the last."""
    dates: tuple           # date strings
    price: tuple           # the price line's closes on those sessions
    price_symbol: str
    rows: tuple            # ((key, condition label, tuple of bools), ...)
    count: tuple           # headwinds on, per session
    total: int             # how many headwinds a session can have on
    #: FOMO on the same sessions, the bottom row, NOT a headwind and never in `count`:
    #: (bars, index of the first session FOMO was read on), each bar (open, high, low,
    #: close) or None where it was not read. The series starts years after the others.
    fomo: Optional[tuple] = None
    #: The price symbol's own daily bars on the same sessions, for the candles and the
    #: volume row: (open, high, low, close, volume) each, or None for a session the
    #: frame cannot give all four prices on. None when the store gave closes only, and
    #: the page then draws the line alone.
    bars: Optional[tuple] = None


def _price_bars(frame, index):
    """The price frame's bars on the history's sessions, or None when it has no open,
    high and low to draw. A missing volume reads as 0: the candles still draw."""
    if frame is None or getattr(frame, "empty", True):
        return None
    if any(c not in frame for c in ("Open", "High", "Low", "Close")):
        return None
    frame = frame.copy()
    frame.index = pd.DatetimeIndex(frame.index)
    if "Volume" not in frame:
        frame["Volume"] = 0.0
    table = frame[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    table = table[~table.index.duplicated(keep="last")].reindex(index)
    table["Volume"] = table["Volume"].fillna(0.0)
    bars = tuple(None if any(v != v for v in row) else tuple(float(v) for v in row)
                 for row in table.itertuples(index=False, name=None))
    return bars if any(b is not None for b in bars) else None


def _fomo_frame(get_bars):
    """FOMO's daily open, high, low and close, with the provisional sibling's newer
    bar appended: the same sessions the FOMO card reads. A close-only frame is given
    its close as all four, so the row still draws, as ticks. None when unreadable."""
    frames = []
    for symbol in (FOMO_SYMBOL, FOMO_SYMBOL + PROVISIONAL_SUFFIX):
        try:
            frame = get_bars(symbol)
        except Exception:  # noqa: BLE001
            frame = None
        if frame is None or frame.empty or "Close" not in frame:
            continue
        frame = frame.copy()
        frame.index = pd.DatetimeIndex(frame.index)
        for column in ("Open", "High", "Low"):
            if column not in frame:
                frame[column] = frame["Close"]
        frame = frame[["Open", "High", "Low", "Close"]].astype(float).dropna().sort_index()
        if frames:
            frame = frame[frame.index > frames[0].index[-1]]
        frames.append(frame)
    if not frames:
        return None
    out = pd.concat(frames)
    return out if len(out) else None


def _fomo_bars(fomo, index):
    """FOMO's bars on the history's sessions: (bars, first session read) or None."""
    if fomo is None or fomo.empty:
        return None
    table = fomo.reindex(index)
    read = table["Close"].notna().to_numpy()
    if not read.any():
        return None
    bars = tuple(None if row.isna().any() else tuple(float(v) for v in row)
                 for _, row in table.iterrows())
    return bars, int(read.argmax())


def headwind_history(flags, price, price_symbol, fomo=None, bars=None):
    """The strips under the price: None unless every headwind in HEADWIND_KEYS has a
    state series, because a count of five possible is not a shorter count of six."""
    if price is None or any(k not in flags for k in HEADWIND_KEYS):
        return None
    table = pd.concat([flags[k].rename(k) for k in HEADWIND_KEYS], axis=1, join="inner")
    table = table.join(price.rename("price"), how="inner").dropna()
    if table.empty:
        return None
    states = table[list(HEADWIND_KEYS)].astype(bool)
    return HeadwindHistory(
        dates=_dates(table.index),
        price=tuple(float(v) for v in table["price"]),
        price_symbol=price_symbol,
        rows=tuple((k, HEADWIND_CONDITIONS[k], tuple(bool(v) for v in states[k]))
                   for k in HEADWIND_KEYS),
        count=tuple(int(v) for v in states.sum(axis=1)),
        total=len(HEADWIND_KEYS),
        fomo=_fomo_bars(fomo, table.index),
        bars=_price_bars(bars, table.index),
    )


def all_on_stretches(history, gap=STRETCH_GAP_SESSIONS):
    """Stretches when every headwind was on: `(first date, last date, sessions on)`,
    oldest first. Runs closer together than `gap` sessions are one stretch."""
    out = []
    last_index = None
    for i, n in enumerate(history.count):
        if n < history.total:
            continue
        if last_index is not None and i - last_index <= gap:
            first, _, sessions = out[-1]
            out[-1] = (first, history.dates[i], sessions + 1)
        else:
            out.append((history.dates[i], history.dates[i], 1))
        last_index = i
    return out


def net_highs_headwind(exchange, highs, lows):
    """One exchange's new 52-week highs minus new lows on the day: below zero is the
    headwind. The daily count, unsmoothed, and each exchange its own headwind, as the
    dashboard reads them. Either leg missing and there is no read."""
    net = _net_highs_daily(highs, lows)
    if net is None or len(net) < 2:
        return None
    value = float(net.iloc[-1])
    return _headwind(
        net_highs_key(exchange), f"{exchange} net new highs",
        "New highs minus new lows · daily", f"{value:+.0f}",
        net < NET_HIGHS_LEVEL,
        f"Flips at {NET_HIGHS_LEVEL:.0f} · needs {_needs(NET_HIGHS_LEVEL - value, '.0f')}",
        _versus(net, higher_is_better=True), net, level=NET_HIGHS_LEVEL)


def lows_share_read(exchange, lows, advancing, declining):
    """An exchange's new lows over its advancing plus declining issues, as a percent,
    on the sessions all three were read. None when any is missing."""
    if lows is None or advancing is None or declining is None:
        return None
    table = pd.concat([lows, advancing + declining], axis=1, join="inner",
                      keys=["lows", "traded"]).dropna()
    table = table[table["traded"] > 0]
    if table.empty:
        return None
    share = table["lows"] / table["traded"] * 100
    return LowsShare(exchange=exchange, value=float(share.iloc[-1]), lows=int(table["lows"].iloc[-1]),
                     traded=int(table["traded"].iloc[-1]),
                     above_last_year=int((share.tail(BREADTH_HISTORY_SESSIONS)
                                          >= LOWS_SHARE_LINE).sum()),
                     path=(_dates(share.tail(PATH_SESSIONS).index),
                           tuple(float(v) for v in share.tail(PATH_SESSIONS))),
                     date=_stamp_of(table.index))


def anomaly_read(key, title, labels, first, second):
    """A pair's anomaly read from the two legs' closes; None without both, or without
    a session they share past the first."""
    if first is None or second is None:
        return None
    changes = pd.concat([first, second], axis=1, join="inner").dropna().pct_change().dropna()
    if changes.empty:
        return None
    a, b = changes.iloc[:, 0], changes.iloc[:, 1]
    flags = anomaly_flags(key, a, b)
    tail = changes.tail(ANOMALY_SESSIONS).index
    sessions = tuple((d.strftime("%Y-%m-%d"), float(a[d]), float(b[d]), flags[d]) for d in tail)
    return AnomalyRead(key=key, title=title, labels=labels,
                       changes=(float(a.iloc[-1]), float(b.iloc[-1])), flag=flags.iloc[-1],
                       sessions=sessions,
                       red=sum(s[3] == RED for s in sessions),
                       green=sum(s[3] == GREEN for s in sessions),
                       date=_stamp_of(changes.index))


def updown_ratio_series(frame, sessions=UPDOWN_SESSIONS):
    """`updown_read`'s ratio at every session: volume on up-close days over volume on
    down-close days across the trailing `sessions`. NaN where no day closed down."""
    f = frame.sort_index()
    close, volume = f["Close"].astype(float), f["Volume"].astype(float)
    direction = np.sign(close.diff())
    up = volume.where(direction > 0, 0.0).rolling(sessions).sum()
    down = volume.where(direction < 0, 0.0).rolling(sessions).sum()
    # The first row has no prior close to compare with, so the first full window is one
    # session later than the rolling sum's own.
    return (up / down.where(down > 0)).iloc[sessions:].dropna()


def updown_headwind(symbol, frame):
    """Up/down volume under UPDOWN_CENTRE: net selling over the last 20 sessions."""
    if frame is None or frame.empty or "Volume" not in frame:
        return None
    ratio = updown_ratio_series(frame)
    if len(ratio) < 2:
        return None
    value = float(ratio.iloc[-1])
    return _headwind(
        f"{symbol.lower()}_updown", f"{symbol} up/down volume",
        f"{UPDOWN_SESSIONS}-day ratio", f"{value:.2f}", ratio < UPDOWN_CENTRE,
        f"Flips at {UPDOWN_CENTRE:.2f} · needs {_needs(UPDOWN_CENTRE - value, '.2f')}",
        _versus(ratio, higher_is_better=True), ratio, level=UPDOWN_CENTRE)


def credit_headwind(series):
    """JNK's 20-day EMA falling. The EMA turns the session the close crosses it, so the
    level that flips the read is the EMA itself."""
    if series is None or len(series) < CREDIT_EMA_SPAN + 2:
        return None
    ema = _credit_ema(series)
    # The seed sessions are the EMA settling, not a direction: read from the span on.
    falling = (ema.diff() < 0).iloc[CREDIT_EMA_SPAN:]
    on = bool(falling.iloc[-1])
    side = "above" if on else "below"
    return _headwind(
        "credit", f"{CREDIT_SYMBOL} {CREDIT_EMA_SPAN} EMA", "Dividend-adjusted",
        "Falling" if on else "Rising", falling,
        f"Turns {'up' if on else 'down'} on a close {side} {ema.iloc[-1]:.2f} "
        f"(now {series.iloc[-1]:.2f})",
        _versus(ema, higher_is_better=True), series, second=ema)


def rotation_headwind(ratio):
    """Staples over Nasdaq above the ratio's 50-day average: defensives leading."""
    if ratio is None or len(ratio) < ROTATION_AVERAGE + 1:
        return None
    average = ratio.rolling(ROTATION_AVERAGE).mean()
    gap = _rotation_gap(ratio)
    on = bool(gap.iloc[-1] > 0)
    return _headwind(
        "rotation", f"{ROTATION_NUMER}/{ROTATION_DENOM} vs {ROTATION_AVERAGE}-day",
        f"Ratio vs its {ROTATION_AVERAGE}-day average", f"{gap.iloc[-1]:+.1f}%", gap > 0,
        f"Flips on a ratio {'below' if on else 'above'} {average.iloc[-1]:.4f}",
        _versus(gap, higher_is_better=False), ratio, second=average)


def _rank(history, value):
    """`(percentile, word, first year)`, the surveys tiles' tuple, by their own rule."""
    h = history.to_numpy()
    return (sentiment.percentile_of(h, value), sentiment.percentile_word(h, value),
            history.index[0].year)


def bond_volatility_read(series):
    if series is None or len(series) < 2:
        return None
    tail = series.tail(VOLATILITY_PATH_SESSIONS)
    return BondVolatility(
        value=float(series.iloc[-1]), change=float(series.iloc[-1] - series.iloc[-2]),
        rank=_rank(series, float(series.iloc[-1])),
        path=(_dates(tail.index), tuple(float(v) for v in tail)),
        date=_stamp_of(series.index))


def _average_correlation(returns, sessions):
    """The mean, over every pair of columns, of the pair's rolling correlation. A pair
    counts on the sessions it has a full window; a session with no pair is dropped."""
    cols = list(returns.columns)
    pairs = [returns[a].rolling(sessions).corr(returns[b])
             for i, a in enumerate(cols) for b in cols[i + 1:]]
    return pd.concat(pairs, axis=1).mean(axis=1, skipna=True).dropna()


def sector_correlation_read(closes):
    """`closes` maps a SECTOR_SYMBOLS symbol to its close series (None when the store
    has none). None with fewer than SECTOR_MIN_FUNDS funds or too little history."""
    held = {s: c for s, c in closes.items() if c is not None and len(c) > SECTOR_SLOW_SESSIONS}
    if len(held) < SECTOR_MIN_FUNDS:
        return None
    returns = pd.concat(held, axis=1).sort_index().pct_change(fill_method=None)
    fast = _average_correlation(returns, SECTOR_FAST_SESSIONS)
    if len(fast) <= COMPARE_SESSIONS:
        return None
    slow = _average_correlation(returns, SECTOR_SLOW_SESSIONS)
    tail = fast.tail(SECTOR_PATH_SESSIONS)
    slow_tail = slow.reindex(tail.index)
    return SectorCorrelation(
        value=float(fast.iloc[-1]),
        change=float(fast.iloc[-1] - fast.iloc[-1 - COMPARE_SESSIONS]),
        slow=float(slow.iloc[-1]) if len(slow) and slow.index[-1] == fast.index[-1] else None,
        median=float(tail.median()),
        rank=_rank(fast, float(fast.iloc[-1])),
        funds=tuple(s for s, _ in SECTOR_SYMBOLS if s in held),
        missing=tuple(s for s, _ in SECTOR_SYMBOLS if s not in held),
        path=(_dates(tail.index), tuple(float(v) for v in tail),
              tuple(None if v != v else float(v) for v in slow_tail)),
        date=_stamp_of(fast.index))


def volatility_read(vix, term, nasdaq=None, bonds=None):
    """The VIX against VIX3M on their shared sessions, or None without both. `bonds`
    is the MOVE index's closes, read on its own beside them."""
    if vix is None or term is None:
        return None
    both = pd.concat([vix, term], axis=1, join="inner", keys=["vix", "term"]).dropna()
    if len(both) < 2:
        return None
    ratio = both["vix"] / both["term"]
    tail = both.tail(VOLATILITY_PATH_SESSIONS)
    return VolatilityRead(
        value=float(both["vix"].iloc[-1]),
        change=float(both["vix"].iloc[-1] - both["vix"].iloc[-2]),
        term=float(both["term"].iloc[-1]),
        ratio=float(ratio.iloc[-1]),
        inverted=bool(ratio.iloc[-1] > 1),
        streak=_run_length(ratio > 1),
        rank=_rank(vix, float(both["vix"].iloc[-1])),   # the VIX's own, longer history
        nasdaq=None if nasdaq is None else float(nasdaq.iloc[-1]),
        bonds=bond_volatility_read(bonds),
        path=(_dates(tail.index), tuple(float(v) for v in tail["vix"]),
              tuple(float(v) for v in tail["term"])),
        date=_stamp_of(both.index),
    )


def _indexer_positioning(market):
    from cotmetrics.indexer import get_indexer
    return get_indexer().get_symbols_data(market, "52")


def equity_positioning(get_positioning=None):
    """The equity index futures of EQUITY_MARKETS then EQUITY_MARKETS_FOLDED as the crowd
    board reads them, plus commercials' net as a series. A market the COT store cannot serve is left out and logged, never
    raised: this is context on a page whose count does not depend on it."""
    import cotmetrics.models as models

    from components import board_traces, controls, tape_context
    # The reports a market's rows replaced, which the crowd board's windows count on
    # the latest view. Read from the live index only when the frames are too: a caller
    # that hands in its own frames gets them scored as they stand.
    get_superseded = (controls.superseded_series if get_positioning is None
                      else (lambda market, column: None))
    get_positioning = get_positioning or _indexer_positioning
    column = (const.COMM_NET_NORM if models.DEFAULT_MODEL.basis == const.BASIS_OI_NORM
              else const.COMM_NET)
    out = []
    for symbol, market in EQUITY_MARKETS + EQUITY_MARKETS_FOLDED:
        try:
            frame = get_positioning(market)
            net = frame[column].astype(float)
            # The position itself, in contracts, whatever basis the index is read on.
            share = pd.to_numeric(frame[const.COMM_NET], errors="coerce").dropna()
        except Exception as e:  # noqa: BLE001 -- unset store, unknown market, old cache
            utils.cot_logger.warning(f"market internals: no positioning for {market}: {e}")
            continue
        if net.notna().sum() < 2 or share.empty:
            continue
        index = tape_context.window_index_frame(
            net, superseded=get_superseded(market, column))
        latest = index.iloc[-1]

        def clean(v):
            return None if v is None or v != v else float(v)

        share.index = pd.DatetimeIndex(share.index)
        tail = share.sort_index().tail(POSITIONING_SERIES_WEEKS)
        # The other two groups on the same weeks; a frame without them draws one group.
        others = []
        for group in (const.LARGE_NET, const.SMALL_NET):
            if group not in frame:
                others = []
                break
            side = pd.to_numeric(frame[group], errors="coerce")
            side.index = pd.DatetimeIndex(side.index)
            others.append(tuple(None if v != v else float(v) for v in side.reindex(tail.index)))
        year = board_traces.WINDOW_LABELS[2]
        out.append(EquityPositioning(
            symbol=symbol, name=market,
            windows=tuple(clean(latest[label]) for label in board_traces.WINDOW_LABELS),
            move=clean(latest["move"]),
            path=tuple(clean(v) for v in index[year].tail(POSITIONING_PATH_WEEKS)),
            start=index.attrs.get("start"),
            value=float(tail.iloc[-1]),
            series=(_dates(tail.index), tuple(float(v) for v in tail)),
            date=_stamp_of(pd.DatetimeIndex(index.index)),
            others=tuple(others),
        ))
    return tuple(out)


def updown_label(ratio):
    """The badge and the verdict. The verdict turns at UPDOWN_CENTRE, agi's
    definition; the heavy tiers are this page's emphasis and change nothing."""
    if ratio >= UPDOWN_HEAVY_ACCUMULATION:
        return "Heavy accumulation", POSITIVE
    if ratio >= UPDOWN_CENTRE:
        return "Accumulation", POSITIVE
    if ratio <= UPDOWN_HEAVY_DISTRIBUTION:
        return "Heavy distribution", NEGATIVE
    return "Distribution", NEGATIVE


def updown_read(symbol, frame, sessions=UPDOWN_SESSIONS):
    """Volume on up-close sessions over volume on down-close sessions, the last
    `sessions` completed sessions. An up session is a close above the prior close,
    so the window needs one extra bar for the first comparison; unchanged closes
    count on neither side."""
    if frame is None or frame.empty or "Volume" not in frame or len(frame) < sessions + 1:
        return None
    f = frame.sort_index().tail(sessions + 1)
    close, volume = f["Close"].astype(float), f["Volume"].astype(float)
    direction = np.sign(close.diff()).iloc[1:]
    vol = volume.iloc[1:]
    up, down = float(vol[direction > 0].sum()), float(vol[direction < 0].sum())
    if down == 0:
        return None
    ratio = up / down
    label, verdict = updown_label(ratio)
    return UpDownRead(symbol, ratio, int((direction > 0).sum()),
                      int((direction < 0).sum()), label, verdict, _stamp_of(f.index))


def asset_row(symbol, series):
    if series is None or len(series) < 2:
        return None
    path = series.tail(PATH_SESSIONS)
    return AssetRow(
        symbol=symbol,
        last=float(series.iloc[-1]),
        day_change=float(series.iloc[-1] / series.iloc[-2] - 1),
        quarter_change=float(path.iloc[-1] / path.iloc[0] - 1),
        path=tuple(float(v) for v in path),
        date=_stamp_of(series.index),
    )


# ── the headline ──────────────────────────────────────────────────────────────

def volume_verdict(updown):
    """QQQ and SPY as one read: positive when both accumulate, negative when both
    distribute, neutral when they disagree or either is missing."""
    verdicts = {r.verdict for r in updown if r is not None}
    if len(updown) == 2 and all(r is not None for r in updown):
        if verdicts == {POSITIVE}:
            return POSITIVE
        if verdicts == {NEGATIVE}:
            return NEGATIVE
    return NEUTRAL


def read_verdicts(snapshot):
    """The six OLD reads' verdicts, in card order, None for a read awaiting data. No
    longer the count (see `headline`); kept because the cards still colour by them."""
    nasdaq = next((r for r in snapshot.net_highs if r.exchange == "Nasdaq"), None)
    return (
        snapshot.fomo.verdict if snapshot.fomo else None,
        nasdaq.verdict if nasdaq else None,
        snapshot.advance_decline.verdict if snapshot.advance_decline else None,
        snapshot.credit.verdict if snapshot.credit else None,
        snapshot.rotation.verdict if snapshot.rotation else None,
        volume_verdict(snapshot.updown) if snapshot.updown else None,
    )


def has_reads(snapshot):
    """True when the store served anything at all: a headwind, or FOMO."""
    return bool(snapshot.headwinds) or snapshot.fomo is not None


def headline(snapshot):
    """`(count, lean)`: "4 of 6 headwinds on" and one sentence. The count is of the
    headwinds the store could serve; one awaiting data is named in the count's
    denominator shrinking, never guessed at."""
    total = len(snapshot.headwinds)
    if not total:
        return "Headwinds awaiting data", "No trend measure could be read."
    on = sum(h.on for h in snapshot.headwinds)
    count = f"{on} of {total} headwinds on"
    if on == total:
        lean = "Every headwind is on."
    elif on == 0:
        lean = "No headwind is on."
    elif on * 2 > total:
        lean = "Most headwinds are on."
    else:
        lean = "Most headwinds are off."
    return count, lean


def summary_sentences(snapshot):
    """One clause per read, the strip under the headline."""
    out = []
    if snapshot.fomo:
        r = snapshot.fomo
        out.append({
            "exhaustion": "the 5-day reading is stretched, buying exhaustion",
            "fear": "the 5-day reading is washed out, broad pessimism",
            "recovery": "the 5-day reading is climbing out of fear",
            "neutral": "the 5-day reading sits mid-range, offering no edge",
            None: "the 5-day reading sits between zones",
        }[r.zone])
    for r in snapshot.net_highs:
        if r.regime == "up":
            out.append(f"{r.exchange} net new highs have led lows for {r.streak} sessions")
        elif r.regime == "down":
            out.append(f"{r.exchange} net new lows have outnumbered highs for {-r.streak} sessions")
        else:
            out.append(f"{r.exchange} net new highs are mixed")
    if snapshot.advance_decline:
        r = snapshot.advance_decline
        out.append(f"{r.share:.0%} of Nasdaq issues advanced on the day")
    if snapshot.credit:
        r = snapshot.credit
        out.append(f"{r.symbol} is {'above' if r.above else 'below'} its "
                   f"{'rising' if r.rising else 'falling'} {r.average_sessions}-day average")
    if snapshot.rotation:
        r = snapshot.rotation
        out.append(f"{r.symbol} is {'above' if r.above else 'below'} its "
                   f"{r.average_sessions}-day average, "
                   f"{'defensives leading' if r.above else 'growth leading'}")
    for r in snapshot.updown:
        out.append(f"{r.symbol} is under {r.label.lower()} on {UPDOWN_SESSIONS}-day volume")
    return out


@dataclass(frozen=True)
class _Dated:
    """A read's newest session, for a read that carries its dates as a tuple."""
    date: str


# ── assembly ──────────────────────────────────────────────────────────────────

def build_snapshot(get_bars=None):
    """Every read the store can serve, and the symbols it cannot. Pure over
    `get_bars(symbol, tier=None)`; the module default reads the store.

    Uncached: the one caller is the nightly static export
    (scripts/export_internals_page.py). The per-request cache keyed on the store's
    dates went with the app's `/internals` page on 2026-11-11."""
    get_bars = get_bars or _get_bars
    awaiting = []

    def closes(symbol, tier=None):
        s = _closes(get_bars, symbol, tier)
        if s is None:
            awaiting.append(symbol)
        return s

    spliced, held = {}, {}

    def series(symbol):
        # A breadth series with its provisional bar, read once: the reads, the
        # headwind, the year of counts and the history all see the same closes.
        if symbol not in spliced:
            spliced[symbol], held[symbol] = _with_provisional(get_bars, symbol)
            if spliced[symbol] is None:
                awaiting.append(symbol)
        return spliced[symbol]

    def rests_on_provisional(read, *symbols):
        return read is not None and any(held.get(s) == read.date for s in symbols)

    fomo = fomo_read(series(FOMO_SYMBOL))
    if fomo is not None:
        fomo = fomo_read(series(FOMO_SYMBOL), bar=_fomo_bar(get_bars, fomo.date))

    net_highs = []
    for exchange, hi, lo in NET_HIGHS_SYMBOLS:
        read = net_highs_read(exchange, series(hi), series(lo))
        if read is not None:
            net_highs.append(read)

    advance_decline = advance_decline_read(series(ADVANCING_SYMBOL), series(DECLINING_SYMBOL))

    credit = trend_read("credit", CREDIT_SYMBOL, closes(CREDIT_SYMBOL, CREDIT_TIER),
                        CREDIT_AVERAGE, risk_on_above=True)

    numer = closes(ROTATION_NUMER, ROTATION_TIER)
    denom = closes(ROTATION_DENOM, ROTATION_TIER)
    ratio = None
    if numer is not None and denom is not None:
        ratio = (numer / denom).dropna()
    rotation = trend_read("rotation", f"{ROTATION_NUMER}/{ROTATION_DENOM}", ratio,
                          ROTATION_AVERAGE, risk_on_above=False)

    updown = []
    for symbol in UPDOWN_SYMBOLS:
        try:
            frame = get_bars(symbol, ASSET_TIER)
        except Exception as e:  # noqa: BLE001 -- same posture as _closes
            utils.cot_logger.warning(f"market internals: no bars for {symbol}: {e}")
            frame = None
        read = updown_read(symbol, frame)
        if read is None:
            awaiting.append(symbol)
        else:
            updown.append(read)

    assets = []
    for symbol in ASSET_SYMBOLS:
        row = asset_row(symbol, closes(symbol, ASSET_TIER))
        if row is not None:
            assets.append(row)

    frames = {}
    for symbol in UPDOWN_SYMBOLS:
        try:
            frames[symbol] = get_bars(symbol, ASSET_TIER)
        except Exception:  # noqa: BLE001 -- already named as awaiting by the loop above
            frames[symbol] = None
    legs = {exchange: (series(hi), series(lo)) for exchange, hi, lo in NET_HIGHS_SYMBOLS}
    pairs = list(legs.values())
    built = {"credit": credit_headwind(_closes(get_bars, CREDIT_SYMBOL, CREDIT_TIER)),
             "rotation": rotation_headwind(ratio)}
    for exchange, (highs, lows) in legs.items():
        built[net_highs_key(exchange)] = net_highs_headwind(exchange, highs, lows)
    for symbol in UPDOWN_SYMBOLS:
        built[f"{symbol.lower()}_updown"] = updown_headwind(symbol, frames[symbol])
    headwinds = tuple(built[k] for k in HEADWIND_KEYS if built.get(k) is not None)
    try:
        price_bars = get_bars(HISTORY_PRICE_SYMBOL, ASSET_TIER)
    except Exception:  # noqa: BLE001 -- the closes read below names the miss
        price_bars = None
    history = headwind_history(
        headwind_flags(legs, frames, _closes(get_bars, CREDIT_SYMBOL, CREDIT_TIER), ratio),
        _closes(get_bars, HISTORY_PRICE_SYMBOL, ASSET_TIER), HISTORY_PRICE_SYMBOL,
        fomo=_fomo_frame(get_bars), bars=price_bars)

    def quiet(symbol):
        # Context only: a miss here is no card, not a symbol the count is waiting for.
        try:
            return _closes(get_bars, symbol)
        except Exception:  # noqa: BLE001
            return None

    volatility = volatility_read(quiet(VOLATILITY_SYMBOL), quiet(VOLATILITY_TERM_SYMBOL),
                                 quiet(VOLATILITY_NASDAQ_SYMBOL),
                                 quiet(VOLATILITY_BOND_SYMBOL))

    sectors = sector_correlation_read(
        {s: _quiet_closes(get_bars, s, SECTOR_TIER) for s, _ in SECTOR_SYMBOLS})

    anomalies = []
    for key, title, (sym_a, tier_a, label_a), (sym_b, tier_b, label_b) in ANOMALY_PAIRS:
        # Context only: a leg the store cannot serve is no card, not a symbol awaited.
        read = anomaly_read(key, title, (label_a, label_b),
                            _quiet_closes(get_bars, sym_a, tier_a),
                            _quiet_closes(get_bars, sym_b, tier_b))
        if read is not None:
            anomalies.append(read)

    breadth = breadth_history(pairs)

    def quiet_series(symbol):
        # Context only: a miss is no line on the card, not a symbol awaited.
        try:
            return _with_provisional(get_bars, symbol)[0]
        except Exception:  # noqa: BLE001
            return None

    lows_shares = []
    for exchange, _, lo in NET_HIGHS_SYMBOLS:
        advancing, declining = ISSUES_SYMBOLS[exchange]
        share = lows_share_read(exchange, series(lo), quiet_series(advancing),
                                quiet_series(declining))
        if share is not None:
            lows_shares.append(share)
    exchanges = {exchange: (hi, lo) for exchange, hi, lo in NET_HIGHS_SYMBOLS}
    every_leg = [s for legs in exchanges.values() for s in legs]
    provisional = [key for key, read, symbols in (
        ("fomo", fomo, (FOMO_SYMBOL,)),
        ("net_highs", _Dated(breadth.dates[-1]) if breadth else None, every_leg),
        *((net_highs_key(x), built[net_highs_key(x)], exchanges[x]) for x in exchanges),
        *((r.exchange, r, exchanges[r.exchange]) for r in net_highs),
        ("advance_decline", advance_decline, (ADVANCING_SYMBOL, DECLINING_SYMBOL)),
    ) if rests_on_provisional(read, *symbols)]

    dates = [r.date for r in [fomo, advance_decline, credit, rotation,
                              *net_highs, *updown, *assets, *headwinds] if r is not None]
    return Snapshot(
        fomo=fomo,
        net_highs=tuple(net_highs),
        advance_decline=advance_decline,
        credit=credit,
        rotation=rotation,
        updown=tuple(updown),
        assets=tuple(assets),
        headwinds=headwinds,
        history=history,
        volatility=volatility,
        breadth=breadth,
        awaiting=tuple(dict.fromkeys(awaiting)),
        date=max(dates) if dates else None,
        provisional=tuple(provisional),
        lows_shares=tuple(lows_shares),
        anomalies=tuple(anomalies),
        sectors=sectors,
    )


def _all_symbols():
    out = [FOMO_SYMBOL, ADVANCING_SYMBOL, DECLINING_SYMBOL, CREDIT_SYMBOL,
           ROTATION_NUMER, ROTATION_DENOM, *UPDOWN_SYMBOLS, *ASSET_SYMBOLS]
    for _, hi, lo in NET_HIGHS_SYMBOLS:
        out += [hi, lo]
    return tuple(dict.fromkeys(out))


def stale_notes(snap, max_days=3):
    """Reads priced more than `max_days` before the newest read, named: a series
    whose delivery stopped is drawn (its reading was true as of its date) but a
    reader comparing cards has to be told the dates differ."""
    if snap.date is None:
        return []
    cutoff = pd.Timestamp(snap.date) - pd.Timedelta(days=max_days)
    named = []
    for label, read in (("FOMO", snap.fomo),
                        ("advancing / declining", snap.advance_decline),
                        ("credit", snap.credit), ("rotation", snap.rotation),
                        ("volatility", snap.volatility)):
        if read is not None and pd.Timestamp(read.date) < cutoff:
            named.append(f"{label} last read {read.date}")
    for read in snap.net_highs:
        if pd.Timestamp(read.date) < cutoff:
            named.append(f"{read.exchange} net new highs last read {read.date}")
    for read in snap.updown:
        if pd.Timestamp(read.date) < cutoff:
            named.append(f"{read.symbol} volume last read {read.date}")
    for row in snap.assets:
        if pd.Timestamp(row.date) < cutoff:
            named.append(f"{row.symbol} last priced {row.date}")
    return named

