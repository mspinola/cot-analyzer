"""The AAII votes card: three shares as read, the recent weeks, and the history block.
Store-free: every test injects its own bars."""
import json

import numpy as np
import pandas as pd
import pytest

from components import aaii_votes as av
from components import sentiment as s
from components import sentiment_static as st
from components.plot_colors import hex_to_rgba
from tests.test_sentiment import COLORS, PALETTE, _fixtures, _no_cot_store  # noqa: F401 (autouse)

WEEKS = pd.date_range("2024-01-04", periods=120, freq="W-THU")


def _legs_bars(weeks=WEEKS, drop=None, missing=None):
    """Bull/neutral/bear fractions that sum to 1, as the store serves them. `drop` removes
    one leg's reading on those dates; `missing` removes a leg's symbol altogether."""
    rng = np.random.default_rng(7)
    bull = rng.uniform(0.25, 0.5, len(weeks))
    neutral = rng.uniform(0.15, 0.35, len(weeks))
    frames = {av.LEGS[0][1]: bull, av.LEGS[1][1]: neutral, av.LEGS[2][1]: 1 - bull - neutral}
    frames = {k: pd.DataFrame({"Close": v}, index=weeks) for k, v in frames.items()}
    if drop is not None:
        sym, dates = drop
        frames[sym] = frames[sym].drop(dates)
    if missing is not None:
        del frames[missing]

    def get_bars(symbol, tier=None):
        if symbol not in frames:
            raise FileNotFoundError(symbol)
        return frames[symbol]
    return frames, get_bars


def test_the_legs_are_percent_and_a_week_missing_one_is_dropped_not_filled():
    frames, get_bars = _legs_bars(drop=(av.AAII_NEUTRAL, WEEKS[[5]]))
    legs = av.legs(get_bars)
    assert list(legs.columns) == ["bullish", "neutral", "bearish"]
    assert WEEKS[5] not in legs.index and len(legs) == len(WEEKS) - 1
    np.testing.assert_allclose(legs.sum(axis=1), 100.0)
    assert legs.loc[WEEKS[0], "bullish"] == pytest.approx(frames[av.LEGS[0][1]]["Close"].iloc[0] * 100)


def test_no_card_without_all_three_legs():
    _, get_bars = _legs_bars(missing=av.AAII_NEUTRAL)
    assert av.legs(get_bars) is None and av.read(get_bars) is None


def test_recent_weeks_are_the_last_four_newest_first():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    legs = av.legs(get_bars)
    assert list(votes.recent.index) == list(legs.index[::-1][:av.RECENT_WEEKS])
    assert votes.last == legs.index[-1].date() and votes.since == legs.index[0].date()
    pd.testing.assert_series_equal(votes.average, legs.mean())


def test_the_high_is_the_largest_share_of_the_last_year_only():
    frames, get_bars = _legs_bars()
    # A bigger bullish week just over a year before the newest must not count.
    old = WEEKS[-1] - pd.Timedelta(days=av.HIGH_DAYS + 7)
    frames[av.LEGS[0][1]].loc[old, "Close"] = 0.99
    frames[av.LEGS[1][1]].loc[old, "Close"] = 0.005
    frames[av.LEGS[2][1]].loc[old, "Close"] = 0.005
    votes = av.read(get_bars)
    legs = av.legs(get_bars)
    year = legs[legs.index > legs.index[-1] - pd.Timedelta(days=av.HIGH_DAYS)]
    for key in ("bullish", "neutral", "bearish"):
        value, when = votes.highs[key]
        assert value == pytest.approx(year[key].max()) and when == year[key].idxmax().date()
    assert votes.highs["bullish"][0] < 99


def test_the_two_halves_stack_the_recent_weeks_and_place_each_high_on_its_own_row():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    recent_fig, history_fig, *_ = av.figures(votes, COLORS)
    assert recent_fig.layout.barmode == history_fig.layout.barmode == "stack"
    recent, history = list(recent_fig.data), list(history_fig.data)
    assert [t.name for t in recent] == [t.name for t in history] == ["Bullish", "Neutral", "Bearish"]
    dates = [f"{s.day(d)}" for d in votes.recent.index]
    for trace, key in zip(recent, ("bullish", "neutral", "bearish")):
        assert list(trace.y) == dates
        np.testing.assert_allclose(trace.x, votes.recent[key].round(1))
    assert recent_fig.layout.annotations[0].text == "Recent weeks"
    # History: the average row stacks all three; each high row holds one leg only.
    assert list(history[0].y) == ["Average", "Bullish high", "Neutral high", "Bearish high"]
    for i, (trace, key) in enumerate(zip(history, ("bullish", "neutral", "bearish"))):
        assert trace.x[0] == pytest.approx(round(votes.average[key], 1))
        filled = [j for j, v in enumerate(trace.x[1:]) if v is not None]
        assert filled == [i] and trace.x[1 + i] == pytest.approx(round(votes.highs[key][0], 1))
    *dated, title = [a.text.strip() for a in history_fig.layout.annotations]
    assert dated == [f"{s.day(votes.highs[k][1])}" for k in ("bullish", "neutral", "bearish")]
    assert title.startswith(f"Since {votes.since:%Y}")


def test_the_blocks_are_the_same_height_so_they_line_up_side_by_side():
    _, get_bars = _legs_bars()
    figs = av.figures(av.read(get_bars), COLORS)
    # Three blocks: the percentile block moved to the percentiles card.
    assert len(figs) == 3 and len({f.layout.height for f in figs}) == 1
    assert [len(f.data[0].y) for f in figs] == [4, 4, 4]


def test_each_block_has_a_fixed_scale_and_no_zoom():
    _, get_bars = _legs_bars()
    *shares, spread = av.figures(av.read(get_bars), COLORS)
    latest = av.latest_figure(av.read(get_bars), COLORS)
    assert list(spread.layout.xaxis.range) == [-av.SPREAD_LIMIT, av.SPREAD_LIMIT]
    assert list(latest.layout.xaxis.range) == av.PERCENTILE_X_RANGE
    for fig in (*shares, spread, latest):
        if fig not in (spread, latest):
            assert list(fig.layout.xaxis.range) == av.X_RANGE
        assert fig.layout.xaxis.fixedrange
        assert fig.layout.yaxis.autorange == "reversed"       # newest week on top
        assert fig.layout.yaxis.type == "category"            # not dates
        # No legend (it wraps at phone width): the subtitle names each colour instead.
        assert fig.layout.showlegend is False
    assert av.X_RANGE[0] == 0 and 100.2 < av.X_RANGE[1] < 101   # rounding room, no more
    assert all(w in av.SUBTITLE for w in ("(green)", "(grey)", "(red)"))
    colors = av.leg_colors(COLORS)
    # The green is the page's bull green toned down to AAII's line; the red is as is.
    assert colors["bullish"] == s.card_green(COLORS) != COLORS.bull
    # On a palette whose bull slot is AAII's own (the default), it is AAII's line colour.
    same = COLORS._replace(bull=PALETTE[s.SENTIMENT_SLOTS["aaii"]])
    assert av.leg_colors(same)["bullish"] == s.sentiment_colors(PALETTE)["aaii"]
    assert colors["bearish"] == s.card_red(COLORS) != COLORS.bear


# ── the published page ────────────────────────────────────────────────────────

def _reads():
    from components import sentiment as s
    _, get_bars = _fixtures()
    return {y: s.build_read(get_bars, lookback_years=y) for y in s.LOOKBACK_YEARS}


def _payload(html):
    m = html.split('<script type="application/json" id="surveys-data">', 1)[1]
    return json.loads(m.split("</script>", 1)[0].replace("<\\/", "</"))


def test_the_published_page_carries_the_card_once_when_votes_are_in():
    _, get_bars = _legs_bars()
    html = st.render(_reads(), COLORS, PALETTE, votes=av.read(get_bars))
    assert html.count(f'<div id="{st.VOTES_ID}" class="votes-grid">') == 1 and av.TITLE in html
    for half in st.VOTES_HALVES:
        assert html.count(f'data-half="{half}"') == 1
    payload = _payload(html)
    assert set(payload[st.VOTES_KEY]) == set(st.VOTES_HALVES)
    assert all(f["layout"]["barmode"] == "stack" for f in payload[st.VOTES_KEY].values())
    # Once, beside the lookbacks, not inside each.
    assert all(st.VOTES_KEY not in v for k, v in payload.items()
               if k not in (st.VOTES_KEY, st.PERCENTILES_KEY))
    # The current readings lead: under the tiles, above the lookback toggle and the
    # two cards it redraws, which sit together under it.
    assert html.index(f'id="{st.READINGS_ID}"') < html.index(f'id="{st.VOTES_ID}"') \
        < html.index('class="lookback"') < html.index(f'id="{st.PRICE_ID}"') \
        < html.index(f'id="{st.COLUMNS_ID}"')


def test_without_votes_the_page_leaves_the_card_out():
    html = st.render(_reads(), COLORS, PALETTE)
    assert f'id="{st.VOTES_ID}"' not in html and st.VOTES_KEY not in _payload(html)


def test_the_blocks_go_across_at_the_same_widths_on_both_pages():
    """The published grid goes two across at the constant, as the app's columns do at
    Bootstrap's md (768px). It never goes four across: in the monitors' 1180px column
    a quarter is 268px, and the block titles ran past it (2026-11-12). The app, with no
    column cap, still goes four across at xxl (1400px)."""
    html = st.render(_reads(), COLORS, PALETTE, votes=av.read(_legs_bars()[1]))
    assert (av.VOTES_SIDE_BY_SIDE_MIN_PX, av.VOTES_ALL_ACROSS_MIN_PX) == (768, 1400)
    assert (f"@media (min-width: {av.VOTES_SIDE_BY_SIDE_MIN_PX}px) {{ .votes-grid "
            "{{ grid-template-columns: repeat(2,".replace("{{", "{")) in html
    assert "repeat(4," not in html


# ── provisional weeks ─────────────────────────────────────────────────────────

def _with_provisional(n_official=118, legs=("bullish", "neutral", "bearish"), stale=True):
    """The official legs cut to `n_official` weeks; the weeks after them served as the
    provisional legs named in `legs`, plus (when `stale`) one the official legs cover."""
    frames, _ = _legs_bars()
    full = dict(frames)
    for (key, sym, _), prov in zip(av.LEGS, av.PROVISIONAL.values()):
        frames[sym] = full[sym].iloc[:n_official]
        p = full[sym].iloc[n_official:]
        if stale:
            p = pd.concat([full[sym].iloc[[n_official - 1]] * 0.5, p])
        if key in legs:
            frames[prov] = p

    def get_bars(symbol, tier=None):
        if symbol not in frames:
            raise FileNotFoundError(symbol)
        return frames[symbol]
    return frames, get_bars, full


def test_provisional_weeks_join_the_recent_rows_only_and_are_flagged():
    _, get_bars, full = _with_provisional()
    votes = av.read(get_bars)
    official = av.legs(get_bars)
    assert len(official) == 118
    want = list(WEEKS[::-1][:av.RECENT_WEEKS])
    assert list(votes.recent.index) == want                 # 2 provisional + 2 official
    assert votes.provisional == tuple(WEEKS[118:])
    assert votes.last == WEEKS[-1].date()
    # The stale provisional week is ignored: the official reading stands.
    assert votes.recent.loc[WEEKS[117], "bullish"] == pytest.approx(
        full[av.LEGS[0][1]]["Close"].iloc[117] * 100)
    # Average and highs are the official weeks' alone.
    pd.testing.assert_series_equal(votes.average, official.mean())
    assert votes.highs == av.summarize(official).highs


@pytest.mark.parametrize("legs", [("bullish", "bearish"), ("neutral",)])
def test_a_provisional_week_missing_a_leg_is_not_shown(legs):
    _, get_bars, _ = _with_provisional(legs=legs)
    votes = av.read(get_bars)
    assert votes.provisional == () and votes.last == WEEKS[117].date()


def test_provisional_weeks_never_stand_in_for_missing_official_legs():
    frames, get_bars, _ = _with_provisional()
    del frames[av.AAII_NEUTRAL]
    assert av.read(get_bars) is None


def test_provisional_rows_draw_and_date_as_any_other_week():
    """Since 2026-11-12 only the page's footer names provisional weeks: readers did not
    use the faint rows and the "prov" beside the date."""
    _, get_bars, _ = _with_provisional()
    votes = av.read(get_bars)
    assert len(votes.provisional) == 2
    fig, *_ = av.figures(votes, COLORS)
    bull = next(t for t in fig.data if t.name == "Bullish")
    assert list(bull.y) == [f"{s.day(d)}" for d in WEEKS[[119, 118, 117, 116]]]
    assert bull.marker.opacity is None
    ink = av.segment_ink("bullish", av.leg_colors(COLORS)["bullish"])
    assert bull.insidetextfont.color == ink
    assert fig.layout.annotations[0].text == "Recent weeks"


def test_without_provisional_weeks_the_card_is_unchanged():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    fig, *_ = av.figures(votes, COLORS)
    assert votes.provisional == () and fig.layout.annotations[0].text == "Recent weeks"
    assert all(t.marker.opacity is None for t in fig.data)


def test_the_app_card_puts_the_blocks_in_md_and_xxl_columns():
    """Two across from Bootstrap's md (768px), all three from xxl (1400px)."""
    import dash_bootstrap_components as dbc

    from pages.analytics import sentiment as page
    _, get_bars = _legs_bars()
    card = page._card("t", None, av.figures(av.read(get_bars), COLORS))
    row = card.children.children[-1]
    assert isinstance(row, dbc.Row) and [c.md for c in row.children] == [6, 6, 6]
    assert [c.xxl for c in row.children] == [4, 4, 4]


# ── bulls minus bears ─────────────────────────────────────────────────────────

def _spread(votes):
    return av.figures(votes, COLORS)[2]


def test_the_spread_block_is_bulls_minus_bears_for_the_recent_weeks():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    fig = _spread(votes)
    bar = fig.data[0]
    want = (votes.recent["bullish"] - votes.recent["bearish"]).round(1)
    assert list(bar.y) == [f"{s.day(d)}" for d in votes.recent.index]
    np.testing.assert_allclose(bar.x, want.clip(-av.SPREAD_LIMIT, av.SPREAD_LIMIT))
    labels = [a.text.strip() for a in fig.layout.annotations[1:]]
    assert [t.split(" (")[0] for t in labels] == [f"{v:+.1f}" for v in want]
    # Green at or above zero, red below: the page's bull and bear.
    for v, c in zip(want, bar.marker.color):
        assert c == hex_to_rgba(s.card_green(COLORS) if v >= 0 else s.card_red(COLORS),
                                av.BAR_OPACITY)


def test_the_average_line_is_the_official_average_spread():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    fig = _spread(votes)
    avg = round(float(votes.average["bullish"] - votes.average["bearish"]), 1)
    dashed = [s for s in fig.layout.shapes if s.line.dash == "dash"]
    assert len(dashed) == 1 and dashed[0].x0 == pytest.approx(avg)
    assert fig.layout.annotations[0].text == f"Bulls minus bears (avg {avg:+.1f} dashed)"
    assert "since 1987 (dashed)" in av.HOW_TO_READ


def test_a_spread_beyond_the_scale_is_pinned_but_labelled_true():
    frames, get_bars = _legs_bars()
    frames[av.LEGS[0][1]].iloc[-1, 0] = 0.80      # bullish 80
    frames[av.LEGS[1][1]].iloc[-1, 0] = 0.15
    frames[av.LEGS[2][1]].iloc[-1, 0] = 0.05      # bearish 5: spread +75
    bar = _spread(av.read(get_bars)).data[0]
    fig = _spread(av.read(get_bars))
    assert bar.x[0] == av.SPREAD_LIMIT
    assert fig.layout.annotations[1].text.strip().startswith("+75.0 (")


def test_provisional_weeks_draw_as_any_other_week_in_the_spread_block_too():
    _, get_bars, _ = _with_provisional()
    bar = _spread(av.read(get_bars)).data[0]
    assert bar.marker.opacity is None
    assert list(bar.y) == [f"{s.day(d)}" for d in WEEKS[[119, 118, 117, 116]]]



# ── percentile beside the spread ──────────────────────────────────────────────

@pytest.mark.parametrize("n, want", [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"),
                                     (11, "11th"), (12, "12th"), (13, "13th"),
                                     (21, "21st"), (22, "22nd"), (23, "23rd"),
                                     (100, "100th"), (101, "101st"), (111, "111th")])
def test_ordinal(n, want):
    assert av.ordinal(n) == want


def test_each_recent_week_carries_its_spread_percentile_among_official_weeks():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    legs = av.legs(get_bars)
    history = (legs["bullish"] - legs["bearish"]).to_numpy()
    want = [max(1, round(float((history <= v).mean()) * 100))
            for v in (votes.recent["bullish"] - votes.recent["bearish"])]
    assert list(votes.spread_pct) == want and all(1 <= p <= 100 for p in want)


def test_a_provisional_week_is_ranked_against_official_weeks_only():
    _, get_bars, _ = _with_provisional()
    votes = av.read(get_bars)
    official = av.legs(get_bars)
    history = (official["bullish"] - official["bearish"]).to_numpy()
    newest = votes.recent.iloc[0]
    assert votes.recent.index[0] in votes.provisional
    assert votes.spread_pct[0] == max(1, round(
        float((history <= newest["bullish"] - newest["bearish"]).mean()) * 100))


def test_the_spread_label_reads_value_then_bracketed_percentile():
    _, get_bars = _legs_bars()
    votes = av.read(get_bars)
    fig = av.figures(votes, COLORS)[2]
    bar = fig.data[0]
    spread = (votes.recent["bullish"] - votes.recent["bearish"]).round(1)
    labels = [a.text.strip() for a in fig.layout.annotations[1:]]
    assert labels == [f"{v:+.1f} ({av.ordinal(p)})" for v, p in zip(spread, votes.spread_pct)]
    assert "percentile" in bar.hovertemplate


def test_spread_labels_sit_on_the_empty_side_of_zero_beyond_the_average():
    """Bearish weeks' labels start right of the dashed average, bullish weeks' end left
    of zero, so no label runs into the date labels however long the bar."""
    frames, get_bars = _legs_bars()
    frames[av.LEGS[0][1]].iloc[-1, 0], frames[av.LEGS[2][1]].iloc[-1, 0] = 0.2, 0.6   # -40
    frames[av.LEGS[0][1]].iloc[-2, 0], frames[av.LEGS[2][1]].iloc[-2, 0] = 0.6, 0.2   # +40
    votes = av.read(get_bars)
    fig = av.figures(votes, COLORS)[2]
    avg = round(float(votes.average["bullish"] - votes.average["bearish"]), 1)
    spread = (votes.recent["bullish"] - votes.recent["bearish"]).round(1)
    for v, a in zip(spread, fig.layout.annotations[1:]):
        if v < 0:
            assert a.xanchor == "left" and a.x == max(0.0, avg)
        else:
            assert a.xanchor == "right" and a.x == min(0.0, avg)
    assert "percentile since 1987 in brackets" in av.HOW_TO_READ


def test_the_weakest_week_on_record_reads_1st_not_0th():
    frames, get_bars = _legs_bars()
    for sym, v in zip((av.LEGS[0][1], av.LEGS[1][1], av.LEGS[2][1]), (0.01, 0.01, 0.98)):
        frames[sym].iloc[-1, 0] = v
    votes = av.read(get_bars)
    assert votes.spread_pct[0] == 1


# ── the percentile block ──────────────────────────────────────────────────────

def test_the_percentile_block_has_a_row_per_history_and_a_dot_per_vote():
    frames, get_bars = _legs_bars()
    votes = av.read(get_bars)
    newest = votes.recent.iloc[0]
    official = av.legs(get_bars)
    fig = av.latest_figure(votes, COLORS)
    tracks, dots = fig.data[:3], fig.data[3:]
    assert all(list(t.x) == [0, 100] and t.hoverinfo == "skip" for t in tracks)
    rows = [f"Since {votes.since:%Y}", "Last 3 years", "Last year"]
    fills = av.leg_colors(COLORS)
    end = official.index[-1]
    for dot, (key, _, label) in zip(dots, av.LEGS):
        pct, word = votes.latest_pct[key]
        assert pct == s.percentile_of(official[key].to_numpy(), newest[key])
        assert word == s.percentile_word(official[key].to_numpy(), newest[key])
        # The windows rank the newest week against the window's EARLIER weeks.
        want = []
        for _, days in av.WINDOWS:
            window = official[(official.index > end - pd.Timedelta(days=days))
                              & (official.index < end)][key]
            want.append(s.percentile_of(window.to_numpy(), newest[key]))
        assert [dict(v)[key][0] for _, v in votes.window_pct] == want
        # The number is the percentile; the place is dodged only where dots would meet.
        assert list(dot.text) == [str(x) for x in (pct, *want)] and list(dot.y) == rows
        assert dot.marker.color == fills[key] and dot.textposition == "middle center"
        assert f"{label} {newest[key]:.1f}%" in dot.customdata[0]
        assert dot.customdata[0].endswith(f"every week since {votes.since:%Y}")
        assert dot.customdata[2].endswith("the last year")
    # The block names each vote in its dots' colour: out of its card, nothing else does.
    assert fig.layout.annotations[0].text == "AAII votes: " + ", ".join(
        f'<span style="color:{fills[k]}"><b>{w}</b></span>'
        for k, w in (("bullish", "bullish"), ("neutral", "neutral"), ("bearish", "bearish")))
    # The median dotted, and no other line that would read as a zone.
    assert [(sh.x0, sh.line.dash) for sh in fig.layout.shapes] == [(50, "dot")]


@pytest.mark.parametrize("values, want", [
    ([26, 4, 96], [26, 4, 96]),                     # clear of each other: unmoved
    ([8, 8, 94], [3.5, 12.5, 94]),                  # one spot: spread about it
    ([13, 5, 91], [13.5, 4.5, 91]),                 # close: pushed apart, centred
    ([1, 2, 60], [0.0, 9.0, 60]),                   # against the end: kept on the track
    ([99, 100, 97], [91.0, 100.0, 82.0]),           # three at the top
    ([50, 45, 55], [50, 41, 59]),                   # a chain of three
])
def test_dots_that_would_cover_each_other_are_dodged_sideways(values, want):
    assert av.dodge(values) == pytest.approx(want)


def test_dodged_dots_never_come_closer_than_the_spacing():
    rng = np.random.default_rng(3)
    for _ in range(500):
        xs = sorted(av.dodge(list(rng.integers(1, 101, 3))))
        assert all(b - a >= av.DOT_SPACING - 1e-9 for a, b in zip(xs, xs[1:]))
        assert 0 <= xs[0] and xs[-1] <= 100


def test_a_provisional_newest_week_is_ranked_on_official_weeks_and_not_tagged():
    frames, get_bars, _ = _with_provisional()
    votes = av.read(get_bars)
    official = av.legs(get_bars)
    assert votes.recent.index[0] in votes.provisional
    newest = votes.recent.iloc[0]
    for key, *_ in av.LEGS:
        assert votes.latest_pct[key][0] == s.percentile_of(official[key].to_numpy(),
                                                           newest[key])
    dots = av.latest_figure(votes, COLORS).data[3:]
    assert all(d.marker.opacity is None for d in dots)
    assert not any("provisional" in h for d in dots for h in d.customdata)


def test_fold_hover_name_moves_the_side_box_into_the_label():
    """Plotly paints the `<extra>` side box white against the dark label, so a date in it
    cannot be read. The text belongs in the label itself, as a bold first line."""
    import plotly.graph_objects as go

    from components import aaii_votes

    fig = go.Figure(go.Bar(x=[1], y=[2], hovertemplate="Up %{y:.1f}%<br>x<extra>%{customdata}</extra>"))
    fig.add_trace(go.Bar(x=[1], y=[2], hovertemplate="plain<extra></extra>"))
    unified = go.Figure(go.Scatter(x=[1], y=[2], hovertemplate="SPY %{y}<extra>SPY</extra>"))
    unified.update_layout(hovermode="x unified")

    out = aaii_votes.fold_hover_name(fig, unified)

    assert out == (fig, unified)
    assert fig.data[0].hovertemplate == "<b>%{customdata}</b><br>Up %{y:.1f}%<br>x<extra></extra>"
    assert fig.data[1].hovertemplate == "plain<extra></extra>"
    assert unified.data[0].hovertemplate == "SPY %{y}<extra>SPY</extra>"
