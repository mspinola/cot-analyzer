"""The market internals page: six daily reads and an ETF table, store-free.

What is pinned: each read's number reproduces from a known series (the up/down
volume ratio from QQQ's own 20 sessions to 2026-09-17, the day the view was
recreated), the published cutoffs are cotmetrics' and this page's own are named,
the headline counts reads rather than averaging them, and a symbol the store does
not hold is named as awaiting rather than drawn or raised.

Store-free: `get_bars` is injected; `_get_bars` is stood in for.
"""
import types

import numpy as np
import pandas as pd
import pytest

import components.market_internals as mi


def _series(values, start="2026-04-01"):
    idx = pd.bdate_range(start, periods=len(values), name="Date")
    return pd.DataFrame({"Close": pd.Series(values, index=idx, dtype=float)})


def _bars(frames):
    def get_bars(symbol, tier=None):
        if symbol not in frames:
            raise FileNotFoundError(symbol)
        return frames[symbol]
    return get_bars


def _walk(n, seed, start="2026-04-01", level=100.0, with_volume=False):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n, name="Date")
    close = level * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    frame = pd.DataFrame({"Close": close}, index=idx)
    if with_volume:
        frame["Volume"] = rng.integers(1_000_000, 5_000_000, n).astype(float)
    return frame


def _universe(n=120):
    """Every symbol the page reads, synthetic, so build_snapshot has a full store."""
    frames = {}
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2026-04-01", periods=n, name="Date")
    frames[mi.FOMO_SYMBOL] = pd.DataFrame(
        {"Close": rng.uniform(20, 80, n)}, index=idx)
    for i, (_, hi, lo) in enumerate(mi.NET_HIGHS_SYMBOLS):
        frames[hi] = pd.DataFrame({"Close": rng.integers(10, 200, n).astype(float)}, index=idx)
        frames[lo] = pd.DataFrame({"Close": rng.integers(10, 200, n).astype(float)}, index=idx)
    frames[mi.ADVANCING_SYMBOL] = pd.DataFrame({"Close": rng.integers(500, 4000, n).astype(float)}, index=idx)
    frames[mi.DECLINING_SYMBOL] = pd.DataFrame({"Close": rng.integers(500, 4000, n).astype(float)}, index=idx)
    for i, symbol in enumerate(mi.ASSET_SYMBOLS):
        frames[symbol] = _walk(n, seed=10 + i, with_volume=True)
    frames[mi.ROTATION_NUMER] = _walk(n, seed=30, with_volume=True)
    # Drawn last, so the series above keep the values their tests were written on.
    for symbol in (mi.NYSE_ADVANCING, mi.NYSE_DECLINING):
        frames[symbol] = pd.DataFrame({"Close": rng.integers(800, 2000, n).astype(float)},
                                      index=idx)
    return frames


# ── FOMO ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("values, label, verdict", [
    ([50, 85], "Stretched", mi.NEGATIVE),
    ([32.23, 46.66], "Middle ground", mi.NEUTRAL),
    ([30, 15], "Washed out", mi.POSITIVE),
    ([15, 30], "Recovering", mi.POSITIVE),     # up from fear, not yet neutral
    ([50, 70], "Between zones", mi.NEUTRAL),   # the 60-80 gap the SWG does not name
])
def test_fomo_zone_labels_are_cotmetrics_zones_in_the_views_words(values, label, verdict):
    read = mi.fomo_read(_series(values)["Close"])
    assert read.label == label
    assert read.verdict == verdict


def test_fomo_change_is_on_the_day_and_the_path_is_a_year():
    values = list(np.linspace(40, 60, 300)) + [32.23, 46.66]
    read = mi.fomo_read(_series(values)["Close"])
    assert read.value == pytest.approx(46.66)
    assert read.change == pytest.approx(14.43)
    assert len(read.path[1]) == mi.FOMO_PATH_SESSIONS
    assert read.path[0][-1] == read.date


# ── net new highs ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("net, streak", [
    ([1, 2, 3], 3),
    ([-1, -2, 0, -1, -1], -2),
    ([1, -1, 0], 0),
    ([5, -3, 4, 6, 6, 6, 6, 6, 6, 6], 8),
    ([], 0),
])
def test_signed_streak_counts_the_last_sessions_sign_and_a_zero_breaks_it(net, streak):
    assert mi.signed_streak(net) == streak


def test_net_highs_regime_label_streak_and_arrows():
    lows = [100] * 12
    highs = [110, 120, 130, 140] + [95, 96, 97, 98, 99, 90, 92, 90]   # eight negative nets
    read = mi.net_highs_read("Nasdaq", _series(highs)["Close"], _series(lows)["Close"])
    assert (read.highs, read.lows, read.net) == (90, 100, -10)
    assert read.regime == "down" and read.streak == -8
    assert read.label == "Negative 8 consecutive days" and read.verdict == mi.NEGATIVE
    assert read.last_three == (-1, -1, -1)


def test_net_highs_without_three_agreeing_sessions_is_mixed():
    lows = [100] * 6
    highs = [90, 92, 95, 97, 96, 105]
    read = mi.net_highs_read("NYSE", _series(highs)["Close"], _series(lows)["Close"])
    assert read.net == 5 and read.regime is None
    assert read.label == "Mixed" and read.verdict == mi.NEUTRAL
    assert read.last_three == (-1, -1, 1) and read.streak == 1


# ── advancing against declining ───────────────────────────────────────────────

@pytest.mark.parametrize("adv, dec, label, verdict", [
    (3459, 1476, "Broad advance", mi.POSITIVE),
    (1000, 3000, "Broad decline", mi.NEGATIVE),
    (2000, 2000, "Mixed", mi.NEUTRAL),
])
def test_advancing_share_labels(adv, dec, label, verdict):
    read = mi.advance_decline_read(_series([adv, adv])["Close"], _series([dec, dec])["Close"])
    assert read.share == pytest.approx(adv / (adv + dec))
    assert (read.label, read.verdict) == (label, verdict)


# ── a series against its average ──────────────────────────────────────────────

def test_credit_below_a_falling_average_is_risk_off():
    values = list(np.linspace(96, 95, 30)) + [94.5]
    read = mi.trend_read("credit", "JNK", _series(values)["Close"], 20, risk_on_above=True)
    assert not read.above and not read.rising
    assert read.label == "Risk off" and read.verdict == mi.NEGATIVE
    assert read.average == pytest.approx(pd.Series(values).tail(20).mean())
    assert read.gap == pytest.approx((94.5 - read.average) / read.average)
    assert len(read.path[1]) == 31 and read.path[2][-1] == pytest.approx(read.average)


def test_credit_above_a_rising_average_is_risk_on():
    values = list(np.linspace(94, 95, 30)) + [96]
    read = mi.trend_read("credit", "JNK", _series(values)["Close"], 20, risk_on_above=True)
    assert read.above and read.rising and read.label == "Risk on"


def test_rotation_below_its_average_is_growth_leading_risk_on():
    """XLP over QQQ: the defensive leg on top, so a ratio UNDER its average is
    growth leading. The opposite orientation from the credit price."""
    values = list(np.linspace(0.12, 0.12, 60)) + [0.1165]
    read = mi.trend_read("rotation", "XLP/QQQ", _series(values)["Close"], 50, risk_on_above=False)
    assert not read.above and read.label == "Risk on" and read.verdict == mi.POSITIVE


def test_the_credit_leg_reads_the_dividend_adjusted_tier():
    """JNK distributes ~6.7% a year monthly, so an ex-dividend notch in the raw
    price reads as a break of the 20-day average. Measured on the real store: the
    raw and adjusted verdicts disagree on about a quarter of sessions in a year,
    and every disagreement in two years is raw-says-risk-off, because a downward
    notch can only push the price under its average. The rotation ratio is on the
    same tier for the dividend-gap reason. Up/down volume is NOT: there the notch
    flips almost no session (0 of QQQ's, 1 of SPY's in two years)."""
    assert mi.CREDIT_TIER == "total"
    assert mi.ROTATION_TIER == "total"
    assert mi.ASSET_TIER == "split"


def test_a_monthly_distribution_notch_alone_flips_the_credit_verdict():
    """The defect the tier change exists to prevent, in one session. A credit price
    drifting gently up sits above its 20-day average; a single drop the size of
    JNK's mean monthly instalment (0.56% of price) puts it below, with nothing about
    credit having changed. On a dividend-adjusted series that session is unchanged
    and the read stays risk on, which is why CREDIT_TIER is the total tier."""
    base = list(np.linspace(95.5, 96.0, 30))
    adjusted = mi.trend_read("credit", "JNK", _series(base + [96.0])["Close"],
                             20, risk_on_above=True)
    raw = mi.trend_read("credit", "JNK",
                        _series(base + [96.0 * (1 - 0.0056)])["Close"],
                        20, risk_on_above=True)
    assert adjusted.above and adjusted.verdict == mi.POSITIVE
    assert not raw.above and raw.verdict == mi.NEGATIVE


def test_too_short_a_series_for_the_average_is_no_read():
    assert mi.trend_read("credit", "JNK", _series([1] * 20)["Close"], 20, True) is None


# ── up/down volume ────────────────────────────────────────────────────────────

# NASDAQ:QQQ daily bars, 2026-08-19 to 2026-09-17, as the TradingView feed served
# them on 2026-09-17 (Labor Day, 2026-09-07, absent). The view read 1.12 with 11 up
# and 9 down that day; this is its reproducer.
QQQ_DATES = ["2026-08-19", "2026-08-20", "2026-08-21", "2026-08-24", "2026-08-25",
             "2026-08-26", "2026-08-27", "2026-08-28", "2026-08-31", "2026-09-01",
             "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-08", "2026-09-09",
             "2026-09-10", "2026-09-11", "2026-09-14", "2026-09-15", "2026-09-16",
             "2026-09-17"]
QQQ_CLOSES = [716.08, 710.93, 713.44, 706.32, 710.72, 711.37, 721.11, 716.43, 716.76,
              707.64, 709.24, 717.67, 718.96, 718.36, 716.31, 708.69, 714.88, 709.18,
              704.54, 704.72, 716.92]
QQQ_VOLUMES = [35801712, 33396416, 33399407, 37443142, 23869646, 20392390, 28723451,
               34105374, 32237181, 35236116, 23476207, 29449781, 32871076, 28341416,
               26763377, 31414409, 26649142, 35218978, 26631661, 35687958, 37138986]


def test_updown_ratio_reproduces_qqq_on_2026_09_17():
    frame = pd.DataFrame({"Close": QQQ_CLOSES, "Volume": QQQ_VOLUMES},
                         index=pd.DatetimeIndex(QQQ_DATES, name="Date"))
    read = mi.updown_read("QQQ", frame)
    assert read.ratio == pytest.approx(1.1225, abs=5e-4)
    assert (read.up_days, read.down_days) == (11, 9)
    assert read.label == "Accumulation" and read.verdict == mi.POSITIVE
    assert read.date == "2026-09-17"


def test_updown_window_is_the_last_twenty_completed_sessions_plus_one_for_the_first_diff():
    frame = pd.DataFrame({"Close": QQQ_CLOSES, "Volume": QQQ_VOLUMES},
                         index=pd.DatetimeIndex(QQQ_DATES, name="Date"))
    assert mi.updown_read("QQQ", frame.tail(20)) is None
    # A longer history gives the same window.
    longer = pd.concat([frame.iloc[:1].rename(index={frame.index[0]: pd.Timestamp("2026-08-18")}),
                        frame])
    assert mi.updown_read("QQQ", longer).ratio == pytest.approx(mi.updown_read("QQQ", frame).ratio)


@pytest.mark.parametrize("ratio, label, verdict", [
    (1.6, "Heavy accumulation", mi.POSITIVE),
    (1.12, "Accumulation", mi.POSITIVE),
    (1.0, "Accumulation", mi.POSITIVE),      # the centre itself is net buying
    (0.99, "Distribution", mi.NEGATIVE),
    (0.8, "Distribution", mi.NEGATIVE),
    (0.60, "Heavy distribution", mi.NEGATIVE),
])
def test_updown_turns_at_agis_centre_line_with_this_pages_heavy_tiers(ratio, label, verdict):
    """The verdict turns at one, which is agi's definition rather than a tuned
    threshold: the ratio is up volume over down volume and one is where they
    balance. There is no neutral band, and a session just over one reads as net
    buying here exactly as it does there. The heavy tiers are this page's own
    emphasis and move no verdict."""
    assert mi.updown_label(ratio) == (label, verdict)
    assert mi.UPDOWN_CENTRE == 1.0


# ── assets ────────────────────────────────────────────────────────────────────

def test_asset_row_carries_the_day_change_and_a_quarter_of_closes():
    frame = _walk(100, seed=1)
    row = mi.asset_row("QQQ", frame["Close"])
    assert row.last == pytest.approx(frame["Close"].iloc[-1])
    assert row.day_change == pytest.approx(frame["Close"].iloc[-1] / frame["Close"].iloc[-2] - 1)
    assert len(row.path) == mi.PATH_SESSIONS
    assert row.quarter_change == pytest.approx(row.path[-1] / row.path[0] - 1)


# ── the headline ──────────────────────────────────────────────────────────────

def test_volume_verdict_needs_both_etfs_to_agree():
    frame = pd.DataFrame({"Close": QQQ_CLOSES, "Volume": QQQ_VOLUMES},
                         index=pd.DatetimeIndex(QQQ_DATES, name="Date"))
    acc = mi.updown_read("QQQ", frame)
    dist = mi.UpDownRead("SPY", 0.6, 8, 12, "Heavy distribution", mi.NEGATIVE, acc.date)
    assert mi.volume_verdict((acc, acc)) == mi.POSITIVE
    assert mi.volume_verdict((dist, dist)) == mi.NEGATIVE
    assert mi.volume_verdict((acc, dist)) == mi.NEUTRAL
    assert mi.volume_verdict((acc,)) == mi.NEUTRAL


# ── assembly, and the failure mode it must not have ───────────────────────────

def test_a_full_store_yields_every_card_and_awaits_nothing():
    snap = mi.build_snapshot(_bars(_universe()))
    assert snap.fomo is not None and snap.advance_decline is not None
    assert {r.exchange for r in snap.net_highs} == {"Nasdaq", "NYSE"}
    assert snap.credit.symbol == "JNK" and snap.rotation.symbol == "XLP/QQQ"
    assert [r.symbol for r in snap.updown] == list(mi.UPDOWN_SYMBOLS)
    assert [r.symbol for r in snap.assets] == list(mi.ASSET_SYMBOLS)
    assert snap.awaiting == ()
    assert snap.date == "2026-09-15"   # 120 business days from 2026-04-01
    assert len(mi.summary_sentences(snap)) == 8
    assert [h.key for h in snap.headwinds] == list(mi.HEADWIND_KEYS)
    count, lean = mi.headline(snap)
    assert count.endswith("of 6 headwinds on") and lean.endswith(".")


def test_a_symbol_the_store_does_not_hold_is_awaited_not_drawn():
    frames = _universe()
    del frames[mi.FOMO_SYMBOL]
    del frames["DIA"]
    del frames["NYSE_NL52W"]
    snap = mi.build_snapshot(_bars(frames))
    assert snap.fomo is None
    assert [r.exchange for r in snap.net_highs] == ["Nasdaq"]
    assert "DIA" not in [r.symbol for r in snap.assets]
    assert set(snap.awaiting) == {mi.FOMO_SYMBOL, "DIA", "NYSE_NL52W"}
    # The NYSE's net needs both its legs, so that headwind is not read; the other
    # five are (the Nasdaq's among them), and the count says five.
    assert [h.key for h in snap.headwinds] == [k for k in mi.HEADWIND_KEYS
                                               if k != "nyse_net_highs"]
    assert mi.headline(snap)[0].endswith("of 5 headwinds on")


def test_an_unset_store_awaits_everything_and_raises_nothing(monkeypatch):
    def unset(symbol, tier=None):
        raise RuntimeError("MARKETDATA_STORE is not set")
    monkeypatch.setattr(mi, "_get_bars", unset)
    snap = mi.build_snapshot()
    assert snap.fomo is None and snap.net_highs == () and snap.assets == ()
    assert set(mi._all_symbols()) <= set(snap.awaiting)
    assert snap.headwinds == () and not mi.has_reads(snap)
    assert mi.headline(snap) == ("Headwinds awaiting data", "No trend measure could be read.")
    assert mi.stale_notes(snap) == []


def test_stale_notes_name_reads_priced_before_the_newest():
    frames = _universe()
    frames[mi.FOMO_SYMBOL] = frames[mi.FOMO_SYMBOL].iloc[:-10]
    snap = mi.build_snapshot(_bars(frames))
    notes = mi.stale_notes(snap)
    assert notes == ["FOMO last read 2026-09-01"]


# ── the six headwinds (the Caruso dashboard's definitions) ────────────────────

def _days(values, start="2026-04-01"):
    return pd.Series([float(v) for v in values],
                     index=pd.bdate_range(start, periods=len(values), name="Date"))


def test_net_highs_headwind_is_one_exchanges_daily_count_below_zero():
    highs = _days([50] * 10)
    lows = _days([10, 10, 10, 10, 60, 60, 60, 20, 20, 30])
    h = mi.net_highs_headwind("Nasdaq", highs, lows)
    # Daily nets: 40 x4, -10 x3, 30, 30, 20. Read unsmoothed, the last one.
    assert h.key == "nasdaq_net_highs" and h.title == "Nasdaq net new highs"
    assert h.display == "+20" and not h.on
    assert h.flip == "Flips at 0 · needs -20"
    assert h.streak == 3                      # above zero for the last three sessions
    assert h.versus == "better"               # 20 against -10 five sessions ago
    assert h.level == 0.0 and h.path[2] is None
    assert h.path[1] == (40, 40, 40, 40, -10, -10, -10, 30, 30, 20)
    worse = mi.net_highs_headwind("NYSE", highs, _days([10] * 9 + [160]))
    assert worse.key == "nyse_net_highs" and worse.on and worse.streak == 1
    assert worse.display == "-110" and worse.flip.endswith("needs +110")
    # Exactly zero is not below zero.
    assert not mi.net_highs_headwind("NYSE", highs, _days([50] * 10)).on
    # One leg missing: no read.
    assert mi.net_highs_headwind("NYSE", highs, None) is None


def test_the_two_exchanges_are_separate_headwinds_and_can_disagree():
    frames = _universe()
    frames["NASDAQ_NL52W"] = frames["NASDAQ_NL52W"] * 0 + 1e6     # lows swamp highs
    frames["NYSE_NL52W"] = frames["NYSE_NL52W"] * 0               # no lows at all
    by_key = {h.key: h for h in mi.build_snapshot(_bars(frames)).headwinds}
    assert by_key["nasdaq_net_highs"].on and not by_key["nyse_net_highs"].on
    assert [mi.net_highs_key(x) for x, _, _ in mi.NET_HIGHS_SYMBOLS] == list(mi.HEADWIND_KEYS[:2])


def test_updown_headwind_is_the_reads_own_ratio_under_one():
    frame = pd.DataFrame({"Close": QQQ_CLOSES, "Volume": QQQ_VOLUMES},
                         index=pd.DatetimeIndex(QQQ_DATES, name="Date"))
    long = _walk(120, seed=5, with_volume=True)
    series = mi.updown_ratio_series(long)
    assert series.iloc[-1] == pytest.approx(mi.updown_read("X", long).ratio)
    # Every point is the 20-session read as of that day.
    assert series.iloc[-8] == pytest.approx(mi.updown_read("X", long.iloc[:-7]).ratio)
    h = mi.updown_headwind("QQQ", long)
    assert h.key == "qqq_updown" and h.on == (series.iloc[-1] < 1.0)
    assert h.display == f"{series.iloc[-1]:.2f}" and h.level == 1.0
    assert h.flip == f"Flips at 1.00 · needs {1.0 - series.iloc[-1]:+.2f}"
    assert 1 <= h.streak <= len(series)
    # A frame with only the 21 bars of one read has one ratio and no history to chart.
    assert mi.updown_headwind("QQQ", frame) is None


def test_credit_headwind_reads_the_emas_direction_and_names_the_turning_close():
    falling = mi.credit_headwind(_days([100 - 0.1 * i for i in range(60)]))
    assert falling.on and falling.display == "Falling" and falling.streak == 40
    ema = _days([100 - 0.1 * i for i in range(60)]).ewm(span=20, adjust=False).mean()
    assert falling.flip == f"Turns up on a close above {ema.iloc[-1]:.2f} (now 94.10)"
    assert falling.versus == "worse" and falling.path[2] is not None
    # Three closes back above the EMA turn it up: the price, not a threshold, decides.
    turned = mi.credit_headwind(_days([100 - 0.1 * i for i in range(57)] + [99, 99, 99]))
    assert not turned.on and turned.display == "Rising" and turned.streak == 3
    assert turned.flip.startswith("Turns down on a close below ")
    assert mi.credit_headwind(_days([100] * 10)) is None


def test_rotation_headwind_is_the_ratio_above_its_fifty_day_average():
    ratio = _days([0.10] * 60 + [0.12] * 5)
    h = mi.rotation_headwind(ratio)
    average = ratio.rolling(50).mean().iloc[-1]
    assert h.on and h.streak == 5
    assert h.display == f"{(0.12 / average - 1) * 100:+.1f}%"
    assert h.flip == f"Flips on a ratio below {average:.4f}"
    assert h.versus == "worse"                # a wider gap is worse, not better
    off = mi.rotation_headwind(_days([0.10] * 60 + [0.08] * 5))
    assert not off.on and off.flip.startswith("Flips on a ratio above ")
    assert mi.rotation_headwind(_days([0.1] * 30)) is None


def test_the_headline_counts_headwinds_and_fomo_is_not_one_of_them():
    snap = mi.build_snapshot(_bars(_universe()))
    on = sum(h.on for h in snap.headwinds)
    assert mi.headline(snap)[0] == f"{on} of 6 headwinds on"
    # FOMO and the advancing share cannot move the count.
    frames = _universe()
    frames[mi.FOMO_SYMBOL] = frames[mi.FOMO_SYMBOL] * 0 + 5.0       # deeply washed out
    frames[mi.ADVANCING_SYMBOL] = frames[mi.ADVANCING_SYMBOL] * 0 + 1.0
    assert mi.headline(mi.build_snapshot(_bars(frames))) == mi.headline(snap)
    assert "fomo" not in mi.HEADWIND_KEYS and len(mi.HEADWIND_KEYS) == 6


def test_the_headlines_sentence_follows_the_count():
    def snap_with(states):
        h = mi.build_snapshot(_bars(_universe())).headwinds[0]
        import dataclasses
        return types.SimpleNamespace(headwinds=tuple(dataclasses.replace(h, on=s) for s in states))
    assert mi.headline(snap_with([True] * 5)) == ("5 of 5 headwinds on", "Every headwind is on.")
    assert mi.headline(snap_with([False] * 5)) == ("0 of 5 headwinds on", "No headwind is on.")
    assert mi.headline(snap_with([True] * 3 + [False] * 2))[1] == "Most headwinds are on."
    assert mi.headline(snap_with([True] * 2 + [False] * 3))[1] == "Most headwinds are off."


def test_run_length_and_versus_are_what_the_cards_say():
    assert mi._run_length([False, True, True, True]) == 3
    assert mi._run_length([True, True, False]) == 1
    assert mi._versus(_days([1, 2, 3, 4, 5, 6]), higher_is_better=True) == "better"
    assert mi._versus(_days([1, 2, 3, 4, 5, 6]), higher_is_better=False) == "worse"
    assert mi._versus(_days([3, 2, 3, 4, 5, 3]), higher_is_better=True) is None
    assert mi._versus(_days([1, 2, 3]), higher_is_better=True) is None


# ── the history under the headwinds ───────────────────────────────────────────

def test_the_history_is_the_cards_own_states_on_the_sessions_all_six_share():
    frames = _universe(200)
    snap = mi.build_snapshot(_bars(frames))
    h = snap.history
    assert [key for key, _, _ in h.rows] == list(mi.HEADWIND_KEYS) and h.total == 6
    assert all(len(flags) == len(h.dates) == len(h.price) == len(h.count)
               for _, _, flags in h.rows)
    # The last session of every row is what that headwind's card says today.
    assert {key: flags[-1] for key, _, flags in h.rows} == {x.key: x.on for x in snap.headwinds}
    assert h.count[-1] == sum(x.on for x in snap.headwinds)
    assert h.count == tuple(sum(flags[i] for _, _, flags in h.rows)
                            for i in range(len(h.dates)))
    # It starts where the slowest headwind does: the 50-day average of the ratio.
    assert h.dates[0] == frames["QQQ"].index[mi.ROTATION_AVERAGE - 1].strftime("%Y-%m-%d")
    assert h.price_symbol == mi.HISTORY_PRICE_SYMBOL
    assert h.price[-1] == frames["QQQ"]["Close"].iloc[-1]


def test_no_history_unless_every_headwind_can_be_read():
    frames = _universe(200)
    del frames["NYSE_NL52W"]                    # the NYSE's net cannot be read
    snap = mi.build_snapshot(_bars(frames))
    assert len(snap.headwinds) == 5 and snap.history is None


def test_stretches_join_runs_that_are_close_and_count_only_all_on_sessions():
    count = [5, 5, 4, 5] + [3] * 30 + [5] + [2] * 5 + [5, 5]
    dates = tuple(d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-01-01", periods=len(count)))
    h = mi.HeadwindHistory(dates=dates, price=(1.0,) * len(count), price_symbol="QQQ",
                           rows=(), count=tuple(count), total=5)
    assert mi.all_on_stretches(h, gap=21) == [
        (dates[0], dates[3], 3),                # the one-session dip does not split it
        (dates[34], dates[41], 3),              # six sessions apart: one stretch
    ]
    assert len(mi.all_on_stretches(h, gap=1)) == 4
    none = mi.HeadwindHistory(dates=dates, price=(1.0,) * len(count), price_symbol="QQQ",
                              rows=(), count=(4,) * len(count), total=5)
    assert mi.all_on_stretches(none) == []


# ── context: volatility and futures positioning ───────────────────────────────

def test_volatility_reads_the_term_structure_and_ranks_the_vix_on_its_own_history():
    vix = _days([15.0] * 300 + [20.0, 30.0, 32.0])
    term = _days([18.0] * 300 + [22.0, 28.0, 29.0]).iloc[40:]      # a shorter history
    read = mi.volatility_read(vix, term, nasdaq=_days([25.0] * 303))
    assert read.value == 32.0 and read.change == 2.0 and read.term == 29.0
    assert read.ratio == pytest.approx(32 / 29) and read.inverted and read.streak == 2
    # Ranked against every VIX session, not only those VIX3M shares.
    assert read.rank == (100, "highest", vix.index[0].year)
    assert read.nasdaq == 25.0
    assert len(read.path[0]) == len(read.path[1]) == len(read.path[2]) == 252
    calm = mi.volatility_read(vix.iloc[:300], term.iloc[:260])
    assert not calm.inverted and calm.streak == 260 and calm.nasdaq is None
    assert mi.volatility_read(vix, None) is None


def test_volatility_is_context_absent_without_its_series_and_never_awaited():
    frames = _universe()
    assert mi.build_snapshot(_bars(frames)).volatility is None
    assert mi.VOLATILITY_SYMBOL not in mi.build_snapshot(_bars(frames)).awaiting
    idx = frames["QQQ"].index
    frames[mi.VOLATILITY_SYMBOL] = pd.DataFrame({"Close": 20.0}, index=idx)
    frames[mi.VOLATILITY_TERM_SYMBOL] = pd.DataFrame({"Close": 22.0}, index=idx)
    with_vol = mi.build_snapshot(_bars(frames))
    assert with_vol.volatility.value == 20.0 and not with_vol.volatility.inverted
    assert mi.headline(with_vol) == mi.headline(mi.build_snapshot(_bars(_universe())))


def _cot_frame(net, weeks=300):
    import cotmetrics.constants as const
    index = pd.date_range("2021-01-05", periods=weeks, freq="W-TUE")
    values = [float(v) for v in net]
    return pd.DataFrame({const.COMM_NET: values, const.LARGE_NET: [-v for v in values],
                         const.SMALL_NET: [v / 2 for v in values], const.COMM_NET_NORM: [v / 100 for v in values],
                         const.COMM_PCT_OI: [v / 7 for v in values]}, index=index)


def test_equity_positioning_is_the_crowd_boards_row_for_each_market():
    """The four window indexes, the change and the path come from the board's own
    rule (`tape_context.window_index_frame`), so the two pages print one set."""
    from components import board_traces, tape_context
    frames = {"S&P 500": _cot_frame([i % 40 for i in range(300)]),
              "Nasdaq": _cot_frame([300 - i for i in range(300)])}

    def get(market):
        return frames[market]                      # any other market raises KeyError
    reads = mi.equity_positioning(get)
    assert [(r.symbol, r.name) for r in reads] == [("ES", "S&P 500"), ("NQ", "Nasdaq")]
    es, nq = reads
    import cotmetrics.constants as const
    import cotmetrics.models as models
    column = (const.COMM_NET_NORM if models.DEFAULT_MODEL.basis == const.BASIS_OI_NORM
              else const.COMM_NET)
    board = tape_context.window_index_frame(frames["S&P 500"][column].astype(float))
    assert es.windows == tuple(float(board.iloc[-1][label]) for label in board_traces.WINDOW_LABELS)
    assert es.move == float(board.iloc[-1]["move"])
    assert es.path == tuple(float(v) for v in board[board_traces.WINDOW_LABELS[2]].tail(52))
    # A market falling every week sits at the bottom of every lookback.
    assert nq.windows == (0.0, 0.0, 0.0, 0.0)
    # The series is commercials' net in contracts (not the share of open interest),
    # three years of it.
    assert es.value == 19.0 and len(es.series[0]) == len(es.series[1]) == 156
    assert es.series[1][-1] == 19.0 and es.date == es.series[0][-1] == "2026-09-29"
    assert es.start == "2021-01-05"
    # The other two groups ride the same weeks: large specs, then small.
    large, small = es.others
    assert len(large) == len(small) == 156 and (large[-1], small[-1]) == (-19.0, 9.5)
    assert mi.equity_positioning(lambda market: pd.DataFrame()) == ()
    assert [s for s, _ in mi.EQUITY_MARKETS] == ["ES", "NQ"]
    assert [s for s, _ in mi.EQUITY_MARKETS_FOLDED] == ["YM", "RTY"]


def test_bond_volatility_is_the_move_index_on_its_own_history():
    vix, term = _days([15.0] * 300), _days([18.0] * 300)
    move = _days([80.0] * 298 + [120.0, 110.0])
    read = mi.volatility_read(vix, term, bonds=move)
    b = read.bonds
    assert b.value == 110.0 and b.change == -10.0
    assert b.rank[0] == 100 and b.rank[2] == move.index[0].year   # only one session higher
    assert len(b.path[0]) == len(b.path[1]) == 252 and b.date == read.date
    # Optional: the VIX read stands without it, and it never touches the count.
    assert mi.volatility_read(vix, term).bonds is None
    assert mi.bond_volatility_read(_days([80.0])) is None
    frames = _universe()
    idx = frames["QQQ"].index
    frames[mi.VOLATILITY_SYMBOL] = pd.DataFrame({"Close": 20.0}, index=idx)
    frames[mi.VOLATILITY_TERM_SYMBOL] = pd.DataFrame({"Close": 22.0}, index=idx)
    without = mi.build_snapshot(_bars(frames))
    frames[mi.VOLATILITY_BOND_SYMBOL] = pd.DataFrame({"Close": 95.0}, index=idx)
    with_move = mi.build_snapshot(_bars(frames))
    assert without.volatility.bonds is None and with_move.volatility.bonds.value == 95.0
    assert mi.VOLATILITY_BOND_SYMBOL not in without.awaiting
    assert mi.headline(with_move) == mi.headline(without)


# ── a year of the counts behind the net-highs headwind ────────────────────────

def test_breadth_history_sums_the_exchanges_and_carries_a_five_day_average():
    frames = _universe(300)
    snap = mi.build_snapshot(_bars(frames))
    b = snap.breadth
    assert len(b.dates) == len(b.highs) == len(b.lows) == len(b.net) == len(b.average) == 252
    highs = sum(frames[hi]["Close"] for _, hi, _ in mi.NET_HIGHS_SYMBOLS)
    lows = sum(frames[lo]["Close"] for _, _, lo in mi.NET_HIGHS_SYMBOLS)
    assert b.highs[-1] == highs.iloc[-1] and b.lows[-1] == lows.iloc[-1]
    assert b.net == tuple(h - lo for h, lo in zip(b.highs, b.lows))
    assert b.average[-1] == pytest.approx(sum(b.net[-5:]) / 5)
    # The summed net is the two headwind cards' own numbers added up.
    cards = [h for h in snap.headwinds if h.key.endswith("net_highs")]
    assert len(cards) == 2 and all(c.date == b.dates[-1] for c in cards)
    assert sum(c.path[1][-1] for c in cards) == b.net[-1]


def test_breadth_history_needs_every_leg_and_marks_an_unfilled_average():
    frames = _universe(300)
    del frames["NYSE_NL52W"]
    assert mi.build_snapshot(_bars(frames)).breadth is None
    short = mi.build_snapshot(_bars(_universe(120))).breadth
    assert len(short.dates) == 120 and short.average[:4] == (None,) * 4
    assert short.average[4] is not None


def test_price_bars_follow_the_history_sessions_and_need_all_four_prices():
    idx = pd.bdate_range("2024-01-01", periods=4)
    frame = pd.DataFrame({"Open": [1.0, 2.0, 3.0, 4.0], "High": [2.0, 3.0, 4.0, 5.0],
                          "Low": [0.5, 1.5, float("nan"), 3.5], "Close": [1.5, 2.5, 3.5, 4.5],
                          "Volume": [10.0, float("nan"), 30.0, 40.0]}, index=idx)
    bars = mi._price_bars(frame, idx[1:])
    assert bars == ((2.0, 3.0, 1.5, 2.5, 0.0), None, (4.0, 5.0, 3.5, 4.5, 40.0))
    assert mi._price_bars(frame.drop(columns="Volume"), idx[:1]) == ((1.0, 2.0, 0.5, 1.5, 0.0),)
    assert mi._price_bars(frame[["Close"]], idx) is None       # closes only: the line alone
    assert mi._price_bars(None, idx) is None


def test_the_history_carries_fomos_bars_beside_the_count_not_in_it():
    frames = _universe(200)
    values = [50.0] * 200
    values[150], values[180] = 10.0, 90.0
    frames[mi.FOMO_SYMBOL] = pd.DataFrame(
        {"Open": values, "High": [v + 5 for v in values], "Low": [v - 5 for v in values],
         "Close": values}, index=frames["QQQ"].index).iloc[100:]
    h = mi.build_snapshot(_bars(frames)).history
    bars, first = h.fomo
    assert len(bars) == len(h.dates)
    offset = 200 - len(h.dates)
    assert first == 100 - offset                      # where the FOMO series starts
    assert all(b is None for b in bars[:first]) and all(b is not None for b in bars[first:])
    assert bars[150 - offset] == (10.0, 15.0, 5.0, 10.0)
    assert bars[180 - offset] == (90.0, 95.0, 85.0, 90.0)
    # A provisional session is the last bar, when the history reaches it.
    # It changes nothing the count is made of.
    plain = _universe(200)
    del plain[mi.FOMO_SYMBOL]
    without = mi.build_snapshot(_bars(plain)).history
    assert without.fomo is None and without.count == h.count and without.total == h.total == 6


def test_a_close_only_fomo_draws_as_ticks():
    frame = mi._fomo_frame(_bars({mi.FOMO_SYMBOL: pd.DataFrame(
        {"Close": [30.0, 40.0]}, index=pd.bdate_range("2026-04-01", periods=2, name="Date"))}))
    assert frame.iloc[-1].tolist() == [40.0, 40.0, 40.0, 40.0]


# ── provisional breadth: the evening's unconfirmed bar ────────────────────────

def _with_siblings(frames, values):
    """`frames` plus a one-bar provisional sibling, dated the next session, for each
    symbol in `values`."""
    out = dict(frames)
    nxt = frames["QQQ"].index[-1] + pd.offsets.BDay(1)
    for symbol, value in values.items():
        out[symbol + mi.PROVISIONAL_SUFFIX] = pd.DataFrame(
            {"Close": [float(value)]}, index=pd.DatetimeIndex([nxt], name="Date"))
    return out, nxt.strftime("%Y-%m-%d")


def test_a_provisional_bar_is_spliced_after_the_official_series_and_named():
    frames = _universe(200)
    plain = mi.build_snapshot(_bars(frames))
    assert plain.provisional == ()
    legs = {s: 500 for _, hi, lo in mi.NET_HIGHS_SYMBOLS for s in (hi, lo)}
    with_bars, day = _with_siblings(frames, {mi.FOMO_SYMBOL: 9.5, **legs,
                                             "NASDAQ_NL52W": 900, "NYSE_NL52W": 900})
    snap = mi.build_snapshot(_bars(with_bars))
    assert snap.fomo.value == 9.5 and snap.fomo.date == day
    assert snap.fomo.change == 9.5 - plain.fomo.value
    assert set(snap.provisional) == {"fomo", "net_highs", "nasdaq_net_highs",
                                     "nyse_net_highs", "Nasdaq", "NYSE"}
    for card in (h for h in snap.headwinds if h.key.endswith("net_highs")):
        assert card.date == day and card.display == "-400" and card.on
    assert snap.breadth.dates[-1] == day
    assert snap.breadth.net[-1] == (500 - 900) * 2
    # The advancing share has no sibling here, so it is as it was and not named.
    assert snap.advance_decline == plain.advance_decline
    assert snap.date == day and mi.stale_notes(snap) == []


def test_a_sibling_at_or_before_the_official_end_is_ignored():
    """The session has settled: the official bar wins, and nothing is provisional."""
    frames = _universe(200)
    plain = mi.build_snapshot(_bars(frames))
    stale = dict(frames)
    stale[mi.FOMO_SYMBOL + mi.PROVISIONAL_SUFFIX] = frames[mi.FOMO_SYMBOL].iloc[[-1]] * 0 + 1.0
    empty = dict(frames)
    empty[mi.FOMO_SYMBOL + mi.PROVISIONAL_SUFFIX] = frames[mi.FOMO_SYMBOL].iloc[:0]
    for case in (stale, empty):
        snap = mi.build_snapshot(_bars(case))
        assert snap.fomo == plain.fomo and snap.provisional == ()


def test_a_provisional_bar_is_never_awaited_and_one_leg_alone_does_not_move_the_net():
    frames = _universe(200)
    plain = mi.build_snapshot(_bars(frames))
    assert not any(s.endswith(mi.PROVISIONAL_SUFFIX) for s in plain.awaiting)
    one_leg, _ = _with_siblings(frames, {"NASDAQ_NH52W": 500})
    snap = mi.build_snapshot(_bars(one_leg))
    # Highs without lows for the new session is no net for it: nothing changes.
    assert snap.net_highs == plain.net_highs and snap.breadth == plain.breadth
    assert "net_highs" not in snap.provisional and "Nasdaq" not in snap.provisional


# ── the NYSE new-lows share (context on the NYSE card) ────────────────────────

def test_the_nyse_lows_share_is_lows_over_issues_advancing_plus_declining():
    lows = _days([10, 40, 120, 130])
    adv, dec = _days([1500, 1000, 600, 700]), _days([1000, 1500, 2400, 2300])
    share = mi.lows_share_read("NYSE", lows, adv, dec)
    assert share.value == pytest.approx(130 / 3000 * 100)
    assert (share.lows, share.traded) == (130, 3000)
    assert share.above_last_year == 2          # 4.0% and 4.33%; 0.4% and 1.6% are under
    assert share.date == lows.index[-1].strftime("%Y-%m-%d") == share.path[0][-1]
    assert share.path[1][-1] == share.value and len(share.path[0]) == 4
    assert share.exchange == "NYSE"
    assert mi.lows_share_read("NYSE", lows, adv, None) is None


def test_each_exchanges_lows_share_is_context_and_never_awaited():
    frames = _universe()
    snap = mi.build_snapshot(_bars(frames))
    assert [s.exchange for s in snap.lows_shares] == ["Nasdaq", "NYSE"]
    for share, (_, _, lo) in zip(snap.lows_shares, mi.NET_HIGHS_SYMBOLS):
        adv, dec = mi.ISSUES_SYMBOLS[share.exchange]
        traded = frames[adv]["Close"].iloc[-1] + frames[dec]["Close"].iloc[-1]
        assert share.value == pytest.approx(frames[lo]["Close"].iloc[-1] / traded * 100)
    del frames[mi.NYSE_ADVANCING]
    without = mi.build_snapshot(_bars(frames))
    assert [s.exchange for s in without.lows_shares] == ["Nasdaq"]
    assert mi.NYSE_ADVANCING not in without.awaiting
    assert mi.headline(without) == mi.headline(snap)


# ── market anomalies (context, never counted) ─────────────────────────────────

@pytest.mark.parametrize("key, first, second, flags", [
    # SPY, VIX: the same way is an anomaly; both up red, both down green.
    ("vix_spy", [0.01, -0.01, 0.01, -0.01, 0.0], [0.02, -0.03, -0.02, 0.05, 0.04],
     [mi.RED, mi.GREEN, None, None, None]),
    # JNK, TLT: opposite ways; TLT up with JNK down red, TLT down with JNK up green.
    ("jnk_tlt", [-0.01, 0.01, 0.01, -0.01, 0.01], [0.01, -0.01, 0.01, -0.01, 0.0],
     [mi.RED, mi.GREEN, None, None, None]),
    # QQQ, XLP: both up with XLP up more red; both down with QQQ down less green.
    ("xlp_qqq", [0.01, 0.02, -0.01, -0.02, 0.01], [0.02, 0.01, -0.02, -0.01, -0.01],
     [mi.RED, None, mi.GREEN, None, None]),
])
def test_anomaly_flags_are_the_dashboards_rules(key, first, second, flags):
    got = mi.anomaly_flags(key, _days(first), _days(second))
    assert list(got) == flags


def test_an_anomaly_read_counts_the_last_twenty_sessions():
    spy = _days([100 * 1.01 ** i for i in range(30)])              # up every day
    vix = _days([20 + (i % 2) for i in range(30)])                 # up, down, up...
    read = mi.anomaly_read("vix_spy", "VIX vs. SPY", ("SPY", "VIX"), spy, vix)
    assert len(read.sessions) == mi.ANOMALY_SESSIONS
    assert read.red == 10 and read.green == 0                      # every VIX up day
    assert read.flag == (mi.RED if vix.iloc[-1] > vix.iloc[-2] else None)
    assert read.changes[0] == pytest.approx(0.01)
    assert read.date == read.sessions[-1][0] == spy.index[-1].strftime("%Y-%m-%d")
    assert mi.anomaly_read("vix_spy", "t", ("a", "b"), spy, None) is None


def test_anomalies_are_context_and_never_awaited():
    frames = _universe()
    frames["VIX"] = _walk(len(frames["QQQ"]), seed=99)
    snap = mi.build_snapshot(_bars(frames))
    assert [r.key for r in snap.anomalies] == [k for k, *_ in mi.ANOMALY_PAIRS]
    del frames["VIX"]
    without = mi.build_snapshot(_bars(frames))
    assert [r.key for r in without.anomalies] == ["jnk_tlt", "xlp_qqq"]
    assert "VIX" not in without.awaiting and mi.headline(without) == mi.headline(snap)


def test_fomo_carries_the_newest_sessions_range_from_its_source():
    frames = _universe(200)
    idx = frames[mi.FOMO_SYMBOL].index
    frames[mi.FOMO_SYMBOL] = pd.DataFrame(
        {"Open": 50.0, "High": 60.0, "Low": 40.0, "Close": frames[mi.FOMO_SYMBOL]["Close"]},
        index=idx)
    snap = mi.build_snapshot(_bars(frames))
    assert snap.fomo.bar == (50.0, 60.0, 40.0, frames[mi.FOMO_SYMBOL]["Close"].iloc[-1])
    # A provisional session's range comes from the sibling, not yesterday's bar.
    nxt = idx[-1] + pd.offsets.BDay(1)
    frames[mi.FOMO_SYMBOL + mi.PROVISIONAL_SUFFIX] = pd.DataFrame(
        {"Open": [41.6], "High": [41.6], "Low": [14.4], "Close": [14.4]},
        index=pd.DatetimeIndex([nxt], name="Date"))
    snap = mi.build_snapshot(_bars(frames))
    assert snap.fomo.value == 14.4 and snap.fomo.bar == (41.6, 41.6, 14.4, 14.4)
    # A close-only series has no range, and the card simply leaves the line out.
    plain = mi.build_snapshot(_bars(_universe(200)))
    assert plain.fomo.bar is None


def test_the_cards_put_credit_on_the_first_row_and_volume_together_on_the_second():
    assert mi.HEADWIND_KEYS == ("nasdaq_net_highs", "nyse_net_highs", "credit",
                                "qqq_updown", "spy_updown", "rotation")


# ── sector correlation: context, never counted ────────────────────────────────

def _sector_frames(n=200, shared=0.0, seed=3, symbols=None):
    """Sector funds whose daily returns are a common factor plus their own noise:
    `shared` is the factor's weight, so 0 is independent funds and 1 is one fund."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-02", periods=n, name="Date")
    common = rng.normal(0, 0.01, n)
    out = {}
    for symbol, _ in mi.SECTOR_SYMBOLS:
        if symbols is not None and symbol not in symbols:
            continue
        own = rng.normal(0, 0.01, n)
        out[symbol] = pd.Series(100 * np.exp(np.cumsum(shared * common + (1 - shared) * own)),
                                index=idx)
    return out


def test_sector_correlation_is_the_mean_pairwise_correlation_of_daily_returns():
    closes = _sector_frames(shared=0.0)
    read = mi.sector_correlation_read(closes)
    # Reproduced by hand: every pair's correlation over the last 20 returns, averaged.
    returns = pd.concat(closes, axis=1).pct_change().tail(mi.SECTOR_FAST_SESSIONS)
    corr = returns.corr().to_numpy()
    by_hand = corr[np.triu_indices_from(corr, k=1)].mean()
    assert read.value == pytest.approx(by_hand, abs=1e-9)
    assert abs(read.value) < 0.25                              # independent funds: near zero
    assert mi.sector_correlation_read(_sector_frames(shared=1.0)).value == pytest.approx(1.0)
    together = mi.sector_correlation_read(_sector_frames(shared=0.7))
    assert together.value > 0.6 and together.slow > 0.6
    assert read.funds == tuple(s for s, _ in mi.SECTOR_SYMBOLS) and read.missing == ()
    dates, fast, slow = read.path
    assert len(dates) == len(fast) == len(slow) == 200 - mi.SECTOR_FAST_SESSIONS
    assert slow[0] is None and slow[-1] == pytest.approx(read.slow)   # the slow line fills later
    assert read.median == pytest.approx(float(np.median(fast)))
    assert read.change == pytest.approx(fast[-1] - fast[-1 - mi.COMPARE_SESSIONS])


def test_sector_correlation_names_the_funds_the_store_lacks_and_needs_enough_of_them():
    nine = [s for s, _ in mi.SECTOR_SYMBOLS if s not in ("XLRE", "XLC")]
    read = mi.sector_correlation_read({**{s: None for s, _ in mi.SECTOR_SYMBOLS},
                                       **_sector_frames(symbols=nine)})
    assert read.funds == tuple(nine) and read.missing == ("XLRE", "XLC")
    few = _sector_frames(symbols=nine[:mi.SECTOR_MIN_FUNDS - 1])
    assert mi.sector_correlation_read(few) is None
    assert mi.sector_correlation_read(_sector_frames(n=mi.SECTOR_SLOW_SESSIONS)) is None


def test_sector_correlation_is_context_read_on_total_return_and_never_awaited():
    frames = _universe()
    without = mi.build_snapshot(_bars(frames))
    assert without.sectors is None                             # one sector fund is not a read
    asked = []
    # The universe already holds XLP (the rotation headwind reads it): that frame stays,
    # and the other ten funds are added on the same sessions.
    idx = frames["QQQ"].index
    sector = {s: pd.DataFrame({"Close": c.to_numpy()[:len(idx)]}, index=idx)
              for s, c in _sector_frames(shared=0.5).items() if s not in frames}

    def get_bars(symbol, tier=None):
        asked.append((symbol, tier))
        if symbol in sector:
            return sector[symbol]
        return _bars(frames)(symbol, tier)

    snap = mi.build_snapshot(get_bars)
    assert snap.sectors is not None and len(snap.sectors.funds) == len(mi.SECTOR_SYMBOLS)
    assert all((s, mi.SECTOR_TIER) in asked for s, _ in mi.SECTOR_SYMBOLS)
    assert snap.awaiting == without.awaiting and mi.headline(snap) == mi.headline(without)
