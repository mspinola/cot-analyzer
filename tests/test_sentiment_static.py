"""The published copy of the sentiment page (sentiment.bluemagicai.com).

What is pinned: every lookback the toggle offers is embedded and parses back, the
local-only line is gone from the published notes and still on the app's, an empty read
refuses to render rather than publishing an empty page, the JSON cannot close its
script element early, `generated_at` carries the spelling publish_pages masks, and the
CDN build is the plotly.js the installed plotly.py bundles. Store-free, as test_sentiment.
"""
import html
import json
import re

import plotly.offline
import pytest

import components.sentiment as s
from components import sentiment_static as st
from tests.test_sentiment import COLORS, PALETTE, _fixtures, _no_cot_store  # noqa: F401 (autouse)


def _reads():
    _, get_bars = _fixtures()
    return {y: s.build_read(get_bars, lookback_years=y) for y in s.LOOKBACK_YEARS}


def _payload(page):
    m = re.search(r'<script type="application/json" id="surveys-data">(.*?)</script>',
                  page, re.S)
    return json.loads(m.group(1))


def test_every_lookback_is_embedded_with_both_figures():
    page = st.render(_reads(), COLORS, PALETTE, generated_at="2026-11-09T12:00Z",
                     clientside_js="")
    data = _payload(page)
    lookbacks = {str(y) for y in s.LOOKBACK_YEARS}
    assert set(data) == lookbacks | {st.PRICE_RAW_KEY, st.PRICE_RAW_KEY + st.NO_SPY}
    for entry in (data[y] for y in lookbacks):
        assert entry["price"]["data"] and entry["columns"]["data"]
        assert [t["key"] for t in entry["tiles"]] == ["naaim", "aaii"]
    assert data["1"]["tiles"] != data["3"]["tiles"]


def test_the_readings_strip_leads_with_each_surveys_number_and_its_index():
    """Three numbers where a paragraph stood: the survey's own value is the figure and
    its index on the lookback is the context, so the two are never confused."""
    reads = _reads()
    read = reads[s.DEFAULT_LOOKBACK]
    tiles = st.survey_tiles(read)
    for tile, r in zip(tiles, s.readings(read)):
        assert tile["label"] == r["label"] and tile["value"] == f"{r['value']:.1f}"
        assert tile["state"] == r["state"] == s.crowd_state(r["index"])
        assert tile["context"] == (f"index {r['index']:.0f} of 100 on its "
                                   f"{s.DEFAULT_LOOKBACK}-year range")
        assert tile["foot"] == st._date(r["date"])       # never "provisional"
    page = st.render(reads, COLORS, PALETTE, clientside_js="")
    strip = page.split(f'id="{st.READINGS_ID}"')[1].split('<div class="lookback"')[0]
    assert strip.count('<div class="tile tier-') == len(tiles) == 2
    assert f'<div class="value">{tiles[0]["value"]}</div>' in strip
    # The sentence it replaced is gone from the page, and the toggle rewrites the tiles.
    assert 'id="summary"' not in page and "On the 3-year range index" not in page
    assert "d.tiles.forEach" in page and "tile.querySelector('.rest').textContent" in page
    # The crowd state leads the context, as a word in the tile's ink, and the toggle
    # rewrites it with the index it is read from.
    assert (f'<div class="ctx"><b class="state">{tiles[0]["state"]}</b> · '
            f'<span class="rest">{tiles[0]["context"]}</span></div>') in strip
    assert "if (state) { state.textContent = t.state; }" in page
    assert ".tile .state { font-weight: 600; color: var(--ink); }" in page
    assert "1-year range" in st.survey_tiles(reads[1])[0]["context"]


def test_each_card_opens_on_one_sentence_with_the_rest_behind_a_toggle():
    from components import aaii_allocation as aa
    from components import aaii_votes as av
    from tests.test_aaii_allocation import _alloc_bars
    from tests.test_aaii_votes import _legs_bars
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="",
                     votes=av.read(_legs_bars()[1]), allocation=aa.read(_alloc_bars()[1]))
    from components import percentiles_card as pc
    pairs = ((pc.SUBTITLE, pc.HOW_TO_READ),
             (s.PRICE_SUBTITLE, s.PRICE_HOW_TO_READ), (av.SUBTITLE, av.HOW_TO_READ),
             (aa.SUBTITLE, aa.HOW_TO_READ), (aa.PRICE_SUBTITLE, aa.PRICE_HOW_TO_READ),
             (s.COLUMNS_SUBTITLE, s.COLUMNS_HOW_TO_READ))
    import html as html_lib
    for lead, how in pairs:
        assert lead.count(". ") == 0 and lead.endswith(".")      # one sentence
        assert f'<div class="sub">{html_lib.escape(lead)}</div>' in page
        assert f"<p>{html_lib.escape(how)}</p></details>" in page
    assert page.count(f"<summary>{s.HOW_TO_READ_LABEL}</summary>") == len(pairs)
    assert "<details open" not in page                           # closed by default


def test_a_phone_opens_the_weekly_charts_on_fewer_years_and_refits_them():
    """Five years is 260 weeks across about 260px. The window is set in the layout the
    page draws, so a lookback flip keeps it, and the y axes are fitted to it."""
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    shift = s.OPEN_YEARS - s.PHONE_OPEN_YEARS
    assert 0 < s.PHONE_OPEN_YEARS < s.OPEN_YEARS
    assert f"start.setFullYear(start.getFullYear() + {shift});" in page
    assert "if (IDS.indexOf(id) >= 0 && layout.xaxis.range)" in page
    # 3Y is still a button there, so the opening view can be returned to.
    assert f"{s.PHONE_OPEN_YEARS}Y" not in st.PHONE_HIDDEN_RANGES
    assert f"({s.PHONE_OPEN_YEARS} on a phone)" in s.PRICE_HOW_TO_READ
    # Fitted on a phone's first draw and after every flip, which keeps the reader's x
    # zoom but not the y ranges a zoom had fitted.
    assert "if (PHONE || !first) { Promise.resolve(done).then(function () { refitNow(id); }); }" in page
    # The fit is the app's own, which first puts every x axis on the reader's window:
    # the range buttons write the top axis alone, so the panels under it came back on
    # the opening window after a redraw (2026-11-19).
    assert "window.dash_clientside.clientside.sync_x_then_refit(id);" in page
    js = st.CLIENTSIDE_JS.read_text(encoding="utf-8")
    assert "sync_x_then_refit: function(graphId)" in js
    assert "{'xaxis.range': [r[0], r[1]]}, graphId);" in js
    # Plotly is handed a copy, so the embedded figures never carry a reader's zoom.
    assert "layout = JSON.parse(JSON.stringify(layout));" in page
    # The figure grows by what the lifted buttons and the wrapped legend take.
    assert (f"var height = (layout.height || 450) + {st.PHONE_BUTTON_LIFT_PX} + (ROOM[id] || 0);"
            in page)
    assert f"var ROOM = {{'{st.PRICE_ID}': {st.PHONE_LEGEND_ROOM_PX}}};" in page


def test_the_published_notes_drop_the_local_only_line_and_the_app_keeps_it():
    reads = _reads()
    page = st.render(reads, COLORS, PALETTE, clientside_js="")
    assert "Local only" not in page and "local only" not in page
    assert any("Local only" in p for p in s.caption(reads[s.DEFAULT_LOOKBACK]))


def test_an_empty_read_refuses_to_render():
    reads = _reads()
    empty = s.SentimentRead(frame=reads[1].frame.iloc[:0], last={},
                            awaiting=(s.NAAIM,), lookback_years=1)
    with pytest.raises(ValueError, match="empty"):
        st.render({**reads, 1: empty}, COLORS, PALETTE, clientside_js="")
    with pytest.raises(ValueError, match="default lookback"):
        st.render({1: reads[1]}, COLORS, PALETTE, clientside_js="")


def test_the_json_cannot_close_its_script_element():
    assert st._script_json({"t": "</script><b>"}) == '{"t":"<\\/script><b>"}'


def test_generated_at_uses_the_spelling_publish_pages_masks():
    page = st.render(_reads(), COLORS, PALETTE, generated_at="2026-11-09T12:00Z",
                     clientside_js="")
    assert '"generated_at":"2026-11-09T12:00Z"' in page
    # Only there: a stamp anywhere else would make every rebuild look like a change.
    assert page.count("2026-11-09T12:00Z") == 1


def test_the_page_inlines_the_apps_refit_handler():
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    assert "autoscale_y_axes" not in page.split("surveys-data")[0]   # sanity: not in head
    full = st.render(_reads(), COLORS, PALETTE)
    assert "autoscale_y_axes: function" in full


def test_the_page_loads_the_plotly_js_its_plotly_py_bundles():
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    version = plotly.offline.get_plotlyjs_version()
    assert f'src="https://cdn.plot.ly/plotly-{version}.min.js"' in page


def test_a_phone_drops_two_zoom_buttons_and_keeps_the_short_ones():
    """Nine buttons overrun a phone-width plot; the page drops 2Y and 15Y there only."""
    html = st.render(_reads(), COLORS, PALETTE)
    assert f"window.matchMedia('{st.PHONE_QUERY}')" in html
    assert '["2Y","15Y"]' in html and "fitted(fig.layout, id)" in html
    assert not {"3M", "6M"} & set(st.PHONE_HIDDEN_RANGES)


def test_a_phone_lifts_the_zoom_buttons_above_the_top_panel_title():
    """Level with the title, the seven buttons left on a phone drew over it."""
    html = st.render(_reads(), COLORS, PALETTE)
    assert f"margin.t = (margin.t || 0) + {st.PHONE_BUTTON_LIFT_PX};" in html
    assert f"y: (rs.y || 1) + {st.PHONE_BUTTON_LIFT_PX} / plotH" in html


def test_the_monitor_row_matches_the_fund_pages_and_marks_this_page():
    """Row one of the header dbmf-tracker's `sites.py` draws on the fund pages (its
    tests/test_site_nav.py pins the same list): the trend funds folded into one entry
    that points at their summary, then ALLW and ORR, then the two market-context sites
    after a divider, with this page (Sentiment) current."""
    links = re.findall(r'<a [^>]*href="([^"]+)"[^>]*>([^<]+)(?:<span class="new">New</span>)?</a>',
                       st._nav())
    assert links == [("https://trend.bluemagicai.com/", "Trend following"),
                     ("https://allw.bluemagicai.com/", "ALLW"),
                     ("https://orr.bluemagicai.com/", "ORR"),
                     ("https://roundhill.bluemagicai.com/", "Roundhill"),
                     ("https://sentiment.bluemagicai.com/", "Sentiment"),
                     ("https://internals.bluemagicai.com/", "Market"),
                     ("https://etf.bluemagicai.com/", "ETF"),
                     ("https://consensus.bluemagicai.com/", "Consensus"),
                     ("https://bluemagicai.com/", "COT Analyzer &rarr;")]
    assert re.findall(r'aria-current="page"[^>]*>([^<]+)<', st._nav()) == ["Sentiment"]
    # The divider sits between the funds and the market-context pair.
    div = st._nav().index('<span class="div"')
    assert st._nav().index("ORR</a>") < div < st._nav().index("Sentiment</a>")
    # No second row here: that one belongs to the trend pages, and the fund pages the
    # group stands for are not linked one by one.
    assert 'class="pages"' not in st._nav() and "dbmf.bluemagicai.com" not in st._nav()
    assert set(st.SITE_TITLES) == {name for name, _ in st.SITES}


def test_a_new_monitor_carries_a_new_chip_until_its_day():
    """Consensus is new (2026-12-18): its link in the row wears a "New" chip, the only
    one that does, and the chip is gone the day after NEW_UNTIL."""
    from datetime import date, timedelta
    assert set(st.NEW_UNTIL) <= {name for name, _ in st.SITES}
    until = st.NEW_UNTIL["Consensus"]
    assert st.is_new("Consensus", until) and not st.is_new("Consensus", until + timedelta(days=1))
    assert not st.is_new("Sentiment", date(2026, 12, 18))
    assert st.new_chip_html("Consensus", date(2026, 12, 18)) == '<span class="new">New</span>'
    assert st.new_chip_html("Consensus", until + timedelta(days=1)) == ""
    if st.is_new("Consensus"):
        nav = st._nav()
        assert nav.count('class="new"') == 1
        assert re.search(r'consensus\.bluemagicai\.com/"[^>]*>Consensus<span class="new">New</span></a>', nav)
    assert "nav.sites .new" in st.base_css()


def test_the_header_is_the_fund_pages_header_with_the_surveys_dates():
    """Eyebrow, accent ticker in the title, and an as-of on the right naming each
    survey's newest week. No build stamp in it: publish_pages masks only the JSON
    one, so a visible stamp would force a push on every rebuild."""
    reads = _reads()
    page = st.render(reads, COLORS, PALETTE, generated_at="2026-11-09T12:00Z",
                     clientside_js="")
    head = re.search(r'<header class="top">.*?</header>', page, re.S).group(0)
    assert f'<div class="eyebrow">{st.EYEBROW}</div>' in head
    assert '<h1><span class="tk">Investor Sentiment</span></h1>' in head
    last = reads[s.DEFAULT_LOOKBACK].last
    for key, label in (("naaim", "NAAIM"), ("aaii", "AAII")):
        assert f"{label} <b>{st._date(last[key])}</b>" in head
    assert "2026-11-09T12:00Z" not in head
    assert page.count("<h1") == 1


def _luminance(hex_color):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def test_the_title_ticker_is_readable_on_the_page():
    """"Surveys" was drawn in the button blue, #002b36 on #1a1a1a: about 1.2 to 1,
    an invisible word (2026-11-10). WCAG's 4.5 to 1 for text, held here."""
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    assert f"--ticker: {st.TICKER_COLOR};" in page
    assert "h1 .tk { font-family: var(--mono); font-weight: 600; color: var(--ticker); }" in page
    hi, lo = sorted((_luminance(st.TICKER_COLOR), _luminance(st.PAGE_COLOR)),
                    reverse=True)
    assert (hi + 0.05) / (lo + 0.05) >= 4.5
    # The focus ring on the Monitors links used the same invisible colour.
    assert "a:focus-visible { outline: 2px solid var(--ticker);" in page


def test_each_survey_tile_shows_its_percentile_three_ways_in_its_tier():
    """A badge at the top right, a gauge under the value and a line in words, all in
    the tier's tone and the tile edged in it, so a glance reads the state (2026-11-12).
    Full history, so the same on every lookback and drawn once, outside the toggle."""
    reads = _reads()
    html = st.render(reads, COLORS, PALETTE)
    strip = html.split(f'id="{st.READINGS_ID}"')[1].split('<div class="lookback"')[0]
    payload = _payload(html)
    for key in ("naaim", "aaii"):
        pct, word, since = s.latest_rank(reads[s.DEFAULT_LOOKBACK], key)
        tier, words = s.percentile_tier(pct, word)
        tile = re.search(rf'<div class="tile tier-{tier}" data-key="{key}" data-survey="{key}">.*?'
                         r'<div class="foot">', strip, re.S).group(0)
        assert f'<div class="rank" title="{s.percentile_phrase(word, since)}">' in tile
        assert f'{word}<small> pctl</small></div>' in tile
        assert f'<i style="left:{pct}%"></i>' in tile
        assert f'<div class="tier">{words} since {since}</div>' in tile
        assert {next(tuple(t["rank"]) for t in payload[str(y)]["tiles"] if t["key"] == key)
                for y in s.LOOKBACK_YEARS} == {(pct, word, since)}
    # The toggle rewrites value, state, context and date only.
    assert "querySelector('.rank')" not in html and "querySelector('.tier')" not in html
    assert f".tile.tier-top, .tile.tier-high {{ --tone: {st.TONE_HIGH}; }}" in html
    assert f".tile.tier-bottom, .tile.tier-low {{ --tone: {st.TONE_LOW}; }}" in html
    assert ".tile:not(.tier-mid) { border-left-color: var(--tone); }" in html


@pytest.mark.parametrize("pct, word, want", [
    (100, s.HIGHEST, (s.TIER_TOP, "Highest")), (1, s.LOWEST, (s.TIER_BOTTOM, "Lowest")),
    (95, "95th", (s.TIER_TOP, "Near its highs")), (90, "90th", (s.TIER_TOP, "Near its highs")),
    (89, "89th", (s.TIER_HIGH, "High")), (80, "80th", (s.TIER_HIGH, "High")),
    (79, "79th", (s.TIER_MID, "In its usual range")), (50, "50th", (s.TIER_MID, "In its usual range")),
    (21, "21st", (s.TIER_MID, "In its usual range")), (20, "20th", (s.TIER_LOW, "Low")),
    (11, "11th", (s.TIER_LOW, "Low")), (10, "10th", (s.TIER_BOTTOM, "Near its lows")),
    (2, "2nd", (s.TIER_BOTTOM, "Near its lows"))])
def test_percentile_tiers(pct, word, want):
    assert s.percentile_tier(pct, word) == want


def test_a_record_reading_says_so_in_its_badge():
    tile = {"key": "naaim", "label": "NAAIM", "value": "99.0", "state": "Mid-range",
            "context": "c", "pct": "highest since 2006", "rank": (100, s.HIGHEST, 2006),
            "foot": "f"}
    out = st._tiles([tile])
    assert '<div class="tile tier-top" data-key="naaim" data-survey="naaim">' in out
    assert '<div class="rank" title="highest since 2006">Highest</div>' in out
    assert '<div class="tier">Highest since 2006</div>' in out


def test_only_the_footer_names_the_provisional_weeks():
    """Readers did not use the provisional marks, which were on every tile date, chart,
    hover and note; since 2026-11-12 one footer sentence carries them."""
    from tests.test_sentiment import _with_aaii_provisional, _with_provisional
    for make in (_with_provisional, _with_aaii_provisional):
        _, get_bars, _ = make()
        reads = {y: s.build_read(get_bars, lookback_years=y) for y in s.LOOKBACK_YEARS}
        html = st.render(reads, COLORS, PALETTE, clientside_js="")
        body = html.split("<body>")[1]
        before, footer = body.split("<footer>")[0], body.split("<footer>")[1].split("</footer>")[0]
        assert "provisional" not in before.lower()
        note = s.provisional_note(reads[s.DEFAULT_LOOKBACK])
        import html as html_lib
        assert footer.startswith(f'<p class="prov">{html_lib.escape(note)}</p>')
        payload = _payload(html)
        assert "provisional" not in json.dumps(payload).lower()
    html = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    assert 'class="prov"' not in html.split("<footer>")[1]


def test_the_page_matches_the_other_monitors_background_and_column():
    """The DBMF, AHLT and ORR pages sit on #0d1013 with #151a1e cards in a 1180px
    column behind a 20px gutter. On the app's #1a1a1a and a 1400px column this page was
    greyer and wider, so the Monitors row jumped sideways on every switch (2026-11-12)."""
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    assert "--page: #0d1013;" in page and "--surface: #151a1e;" in page
    assert "*, *::before, *::after { box-sizing: border-box; }" in page
    assert "body { padding-inline: 20px; padding-block: 28px 56px; }" in page
    assert "main { max-width: 1180px; margin: 0 auto; }" in page


def test_the_text_is_the_fund_pages_white_and_grey_not_the_apps_cream():
    """The DBMF, AHLT and ORR pages (dbmf-tracker's templates, dark theme) set
    --ink #eef2f5, --ink-2 #b6bfc8 and --muted #7f8993. This page took the app's pair,
    Solarized's cream, in its stylesheet and in every figure's labels; neither colour
    may survive anywhere on the published page, solid or translucent."""
    import viz_constants as vc
    assert (st.INK, st.INK_2, st.MUTED) == ("#eef2f5", "#b6bfc8", "#7f8993")
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    assert "--ink: #eef2f5; --ink-2: #b6bfc8;" in page and "--muted: #7f8993;" in page
    lowered = page.lower()
    for app in (vc.TEXT_COLOR, vc.BRIGHTER_TEXT_COLOR):
        assert app.lower() not in lowered
        assert st._rgb_prefix(app) not in page
    # The figures' labels moved with the stylesheet, not just the page around them.
    assert page.count("#b6bfc8") > 100


def test_page_ink_swaps_solid_and_translucent_forms_and_nothing_else():
    import viz_constants as vc
    from components.plot_colors import hex_to_rgba
    text = f'{vc.TEXT_COLOR} {vc.TEXT_COLOR.upper()} {hex_to_rgba(vc.TEXT_COLOR, 0.3)} #dc322f'
    assert st.page_ink(text) == f'{st.INK_2} {st.INK_2} {hex_to_rgba(st.INK_2, 0.3)} #dc322f'
    assert st.page_ink(vc.BRIGHTER_TEXT_COLOR) == st.INK


def test_the_price_card_carries_its_scale_and_shading_switches():
    """The as-read figure is embedded once (it does not follow the lookback), and the
    shading is dropped in the browser by legend group, so no figure is embedded twice."""
    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")
    raw = _payload(page)[st.PRICE_RAW_KEY]
    assert raw["layout"]["meta"]["refit"]["axes"] == ["yaxis", "yaxis2", "yaxis3"]
    for value, label in s.SCALES:
        assert f'data-scale="{value}"' in page and f">{label}</button>" in page
    assert f'data-scale="{s.SCALE_INDEX}" aria-pressed="true"' in page
    assert 'data-bands="on" aria-pressed="true"' in page and 'data-bands="off"' in page
    assert "indexOf('drawdown') === 0" in page
    # The SPY panel switch: each price figure once more without the panel.
    data = _payload(page)
    assert 'data-spy="on" aria-pressed="true"' in page and 'data-spy="off"' in page
    for fig in (data[st.PRICE_RAW_KEY + st.NO_SPY],
                data[str(s.DEFAULT_LOOKBACK)]["price" + st.NO_SPY]):
        assert "SPY" not in [t.get("name") for t in fig["data"]]
    # The switches are not lookback buttons: the lookback handler must not take them.
    assert page.count('class="switches"') == 1


# ── folding and the survey filter ─────────────────────────────────────────────

def test_every_card_folds_from_its_title_and_carries_its_survey():
    import re

    from components import aaii_allocation as aa
    from components import aaii_say_do as sd
    from components import aaii_votes as av
    from tests.test_aaii_say_do import _bars
    from tests.test_aaii_votes import _legs_bars
    _, get_bars = _bars()
    _, votes_bars = _legs_bars()
    page = st.render(_reads(), COLORS, PALETTE, votes=av.read(votes_bars),
                     allocation=aa.read(get_bars), say_do=sd.read(get_bars))
    body = page.split("<body>")[1].split("<script")[0]
    cards = re.findall(r'<section class="card" data-card="([^"]+)" data-survey="([^"]+)"(?: data-summary)?>'
                       r'<h2><button type="button" class="fold" aria-expanded="true">', body)
    assert body.count('<section class="card"') == len(cards)
    surveys = dict(cards)
    assert surveys[st.PRICE_ID] == surveys[st.COLUMNS_ID] == st.BOTH
    assert surveys[st.VOTES_ID] == surveys[st.ALLOCATION_ID] == st.AAII
    assert surveys[st.ALLOCATION_PRICE_ID] == surveys[st.SAY_DO_ID] == st.AAII
    # Each card's data-card is unique, so a remembered fold names one card.
    assert len(surveys) == len(cards)
    assert "localStorage.getItem('surveys-folded')" in page
    assert ".card.folded > :not(h2) {" in page


def test_the_filter_marks_tiles_and_blocks_and_never_hides_itself():
    from components import aaii_allocation as aa
    from tests.test_aaii_say_do import _bars
    _, get_bars = _bars()
    page = st.render(_reads(), COLORS, PALETTE, allocation=aa.read(get_bars))
    body = page.split("<body>")[1].split("<script")[0]
    flt = body.split(f'id="{st.FILTER_ID}"')[1].split("</div>")[0]
    assert [b for b in ("all", "naaim", "aaii") if f'data-show="{b}"' in flt] == [
        "all", "naaim", "aaii"]
    assert "data-survey" not in flt
    # The filter is not a lookback control: that script binds every `.lookback button`.
    assert f'<div class="pick" id="{st.FILTER_ID}"' in body
    assert body.index(f'id="{st.FILTER_ID}"') < body.index(f'id="{st.READINGS_ID}"')
    assert f'data-key="{st.STOCKS_KEY}" data-survey="aaii"' in body
    # The price chart drops the other survey's traces, by name.
    assert "n.indexOf('AAII') === 0" in page and "'#' + v" in page


def test_the_columns_chart_folds_panel_by_panel_from_its_titles():
    page = st.render(_reads(), COLORS, PALETTE)
    # Drawn through the folding step on every lookback draw, and redrawn on a click.
    assert ": id === '" + st.COLUMNS_ID + "' ? columnsFigure(d[KEYS[id]])" in page
    assert "plotOf('" + st.COLUMNS_ID + "').on('plotly_clickannotation'" in page
    assert f"localStorage.getItem('{st.PANEL_STORE_KEY}')" in page
    assert f"#{st.COLUMNS_ID} .annotation, #{st.COLUMNS_ID} .annotation * {{ cursor: pointer; }}" in page
    # The script's assumption: one title annotation per panel, in panel order.
    fig = _payload(page)[str(s.DEFAULT_LOOKBACK)]["columns"]["layout"]
    axes = sorted((k for k in fig if k.startswith("yaxis")),
                  key=lambda k: -fig[k]["domain"][1])
    titles = fig["annotations"][:len(axes)]
    assert [round(a["y"], 6) for a in titles] == [round(fig[k]["domain"][1], 6) for k in axes]


def test_the_columns_x_axes_are_dates_even_with_nothing_visible():
    fig = s.columns_figure(_reads()[s.DEFAULT_LOOKBACK], COLORS, PALETTE)
    assert all(fig.layout[k].type == "date" for k in fig.layout
               if k.startswith("xaxis") and fig.layout[k] is not None)


def test_the_stax_card_is_drawn_dated_and_credited():
    from components import stax_card as sc
    stax = sc.read()
    page = st.render(_reads(), COLORS, PALETTE, stax=stax)
    assert set(_payload(page)[st.STAX_KEY]) == set(st.STAX_BLOCKS)
    assert f'data-card="{st.STAX_ID}" data-survey="{st.SCHWAB}"' in page
    assert f"Schwab <b>{stax.last:%b %Y}</b>" in page
    assert sc.SOURCE in page.split("<footer>")[1].split("</footer>")[0]
    without = st.render(_reads(), COLORS, PALETTE)
    assert sc.TITLE not in without and sc.SOURCE not in without


def test_the_meisler_card_is_drawn_dated_credited_and_filtered():
    from components import meisler_card as mc
    poll = mc.read()
    page = st.render(_reads(), COLORS, PALETTE, meisler=poll)
    assert set(_payload(page)[st.MEISLER_KEY]) == set(mc.blocks(poll))
    assert f'data-card="{st.MEISLER_ID}" data-survey="{st.MEISLER}"' in page
    assert f"Meisler <b>{st._date(poll.last)}</b>" in page
    assert html.escape(mc.SOURCE) in page.split("<footer>")[1].split("</footer>")[0]
    assert 'data-show="meisler"' in page
    buttons = re.findall(r'data-show="(\w+)"', page)
    assert buttons == ["summary", "naaim", "aaii", "meisler", "all"]
    # Its summary tile: the newest net spread, dated by the Saturday.
    assert f"{poll.frame['net'].iloc[-1]:+.1f}" in page and "Meisler poll, net Up" in page
    tile = st.meisler_tile(poll)
    assert f"from {poll.frame.index[-2]:%b} {poll.frame.index[-2].day}" in tile["context"]
    without = st.render(_reads(), COLORS, PALETTE)
    assert mc.TITLE not in without and 'data-show="meisler"' not in without


def test_bofa_and_schwab_have_a_button_only_with_their_card():
    import re

    from components import bofa_card, stax_card

    def shown(**cards):
        page = st.render(_reads(), COLORS, PALETTE, **cards)
        return page, re.findall(r'data-show="(\w+)"', page)
    page, buttons = shown(bofa=bofa_card.read(), stax=stax_card.read())
    assert buttons == ["summary", "naaim", "aaii", "bofa", "schwab", "all"]
    # What draws NAAIM and AAII together has to hide under the other two surveys.
    for tag in (f'data-card="{st.PRICE_ID}"', f'data-card="{st.COLUMNS_ID}"', 'class="lookback"', 'id="notes"'):
        assert f'{tag} data-survey="{st.BOTH}"' in page
    assert shown()[1] == ["summary", "naaim", "aaii", "all"]
    assert shown(stax=stax_card.read())[1] == ["summary", "naaim", "aaii", "schwab", "all"]


def test_the_bofa_card_is_drawn_dated_and_credited():
    from components import bofa_card as bc
    bofa = bc.read()
    page = st.render(_reads(), COLORS, PALETTE, bofa=bofa)
    assert set(_payload(page)[st.BOFA_KEY]) == set(st.BOFA_BLOCKS)
    assert f'data-card="{st.BOFA_ID}" data-survey="{st.BOFA}"' in page
    assert f"BofA <b>{bofa.last:%b %Y}</b>" in page
    assert bc.SOURCE in page.split("<footer>")[1].split("</footer>")[0]
    without = st.render(_reads(), COLORS, PALETTE)
    assert bc.TITLE not in without and bc.SOURCE not in without


def test_the_page_opens_on_a_summary_of_every_survey():
    """Tiles for every survey, the percentiles card and the one chart that draws the
    surveys together. Each survey's own cards wait behind its button."""
    import re

    from components import bofa_card, stax_card
    page = st.render(_reads(), COLORS, PALETTE, bofa=bofa_card.read(), stax=stax_card.read())
    body = page.split("<body>")[1].split("<script")[0]
    flt = body.split(f'id="{st.FILTER_ID}"')[1].split("</div>")[0]
    assert re.findall(r'data-show="(\w+)" aria-pressed="true"', flt) == [st.SUMMARY]
    # What the summary keeps, and nothing else.
    kept = re.findall(r'<(?:section|div) class="[^"]*"(?: data-card="([^"]+)")?[^>]*data-summary', body)
    marked = re.findall(r'<[^>]*data-summary[^>]*>', body)
    assert [m for m in marked if f'id="{st.READINGS_ID}"' in m]
    assert [m for m in marked if 'class="lookback"' in m]
    # (The percentiles card joins them when the read carries percentile blocks.)
    cards = {k for k in kept if k}
    assert st.PRICE_ID in cards and cards <= {st.PERCENTILES_ID, st.PRICE_ID}
    assert len(marked) == 2 + len(cards)
    assert "summary=True" in __import__("inspect").getsource(st._percentiles_card)
    for card in (st.BOFA_ID, st.STAX_ID, st.COLUMNS_ID):
        assert f'data-card="{card}" data-survey' in body
        assert f'data-card="{card}" data-survey="' in body and not re.search(
            rf'data-card="{card}"[^>]*data-summary', body)
    # The two monthly surveys have a tile each, so the summary covers all of them.
    fms, stax = bofa_card.read(), stax_card.read()
    for key, value in ((st.BOFA, f"{fms.frame['cash'].iloc[-1]:.1f}%"),
                       (st.SCHWAB, f"{stax.frame['score'].iloc[-1]:.2f}")):
        tile = body.split(f'data-key="{key}" data-survey="{key}">')[1].split('<div class="foot">')[0]
        assert f'<div class="value">{value}</div>' in tile and " from " in tile
        assert 'class="rank"' not in tile   # too short a history to rank
    assert f'data-key="{st.BOFA}"' not in st.render(_reads(), COLORS, PALETTE)
    # The script opens on the summary whatever the address, and All is a link (#all).
    assert f"setFilter(location.hash ? location.hash.slice(1) : '{st.SUMMARY}', true);" in page
    assert "el.closest('[data-summary]')" in page


def test_a_tile_says_how_far_the_month_moved():
    import pandas as pd
    since = pd.Timestamp("2026-11-01")
    assert st._moved(-0.1, " points", since) == "down 0.1 points from Nov"
    assert st._moved(5.94, "", since) == "up 5.94 from Nov"
    assert st._moved(2.0, "", since) == "up 2 from Nov"
    assert st._moved(0.0, "", since) == "unchanged from Nov"


def test_the_eyebrow_names_only_the_sources_on_the_page():
    """Since the page became "Investor Sentiment" (2026-12-21) the title names no source;
    the eyebrow does, in page order, each later one only with its card."""
    assert st.header_eyebrow() == "AAII · NAAIM · against SPY"
    assert (st.header_eyebrow(bofa=1, meisler=1, stax=1)
            == "AAII · NAAIM · BofA FMS · Schwab STAX · Meisler poll · against SPY")
    assert st.header_eyebrow(stax=1) == "AAII · NAAIM · Schwab STAX · against SPY"
    from components import stax_card
    page = st.render(_reads(), COLORS, PALETTE, stax=stax_card.read())
    assert '<div class="eyebrow">AAII · NAAIM · Schwab STAX · against SPY</div>' in page
    assert f"<title>{st.TITLE}</title>" in page


def test_the_later_surveys_tiles_say_where_the_reading_stands():
    """BofA against its own rule lines, Schwab against its range, Meisler by rank: a
    change from last month alone does not say whether the number is high or low."""
    from components import bofa_card, meisler_card, stax_card
    fms = bofa_card.read()
    cash = float(fms.frame["cash"].dropna().iloc[-1])
    state = st.bofa_tile(fms)["state"]
    assert ("sell line" in state and "buy" not in state) == (cash <= bofa_card.SELL_AT)
    assert ("buy line" in state and "sell" not in state) == (cash >= bofa_card.BUY_AT)
    score = stax_card.read().frame["score"].dropna()
    assert f"{score.min():.1f} to {score.max():.1f}" in st.stax_tile(stax_card.read())["state"]
    poll = meisler_card.read()
    below, total = meisler_card.rank(poll)
    state = st.meisler_tile(poll)["state"]
    assert state.endswith(f"of {total} polls")
    # Ranked from the nearer end, so a bearish poll is not "97th most bullish".
    assert ("bullish" in state) == (total - below + 1 <= below)


def test_tiles_open_their_surveys_view_and_six_sit_three_by_two():
    from components import bofa_card, meisler_card, stax_card
    page = st.render(_reads(), COLORS, PALETTE, bofa=bofa_card.read(),
                     stax=stax_card.read(), meisler=meisler_card.read())
    strip = page.split(f'id="{st.READINGS_ID}"')[1].split('<section')[0]
    assert set(re.findall(r'<div class="label"><a href="#(\w+)">', strip)) == {
        st.NAAIM, st.AAII, st.BOFA, st.SCHWAB, st.MEISLER}
    # Five tiles here (no allocation tile), so the auto-fit row is left alone.
    assert 'class="tiles"' in page and "#" + st.READINGS_ID + " .label a" in page
    six = st._tiles([{"key": k, "label": k, "value": "1", "context": "c", "foot": "f"}
                     for k in ("naaim", "aaii", st.STOCKS_KEY, st.BOFA, st.SCHWAB, st.MEISLER)])
    assert 'class="tiles by3"' in six
    assert "hashchange" in page and ".pick {{ flex-wrap: wrap; }}".replace("{{", "{").replace("}}", "}") in page


def test_the_lookback_sits_with_the_price_cards_switches():
    page = st.render(_reads(), COLORS, PALETTE)
    card = page.split(f'data-card="{st.PRICE_ID}"')[1].split("</section>")[0]
    assert '<div class="controls"><div class="lookback"' in card
    assert card.index('class="lookback"') < card.index('class="switches"') < card.index(f'id="{st.PRICE_ID}"')


def test_the_later_fixes_of_the_page_review_hold():
    """2026-12-26: every source linked from its date, AAII's deep dives beside AAII, the
    notes under their charts, one date spelling, and hidden charts drawn when shown."""
    import pandas as pd

    from components import aaii_allocation as aa
    from components import aaii_say_do as sd
    from components import bofa_card, meisler_card, stax_card
    from tests.test_aaii_say_do import _bars
    _, get_bars = _bars()
    page = st.render(_reads(), COLORS, PALETTE, allocation=aa.read(get_bars),
                     say_do=sd.read(get_bars), bofa=bofa_card.read(),
                     stax=stax_card.read(), meisler=meisler_card.read())
    asof = page.split('<div class="asof">')[1].split("</div>")[0]
    assert asof.count("<a href=") == 6 and all(url in asof for url in st.SOURCE_LINKS.values())
    # AAII's own charts sit together, above BofA.
    order = [page.index(f'data-card="{c}"') for c in (
        st.ALLOCATION_ID, st.ALLOCATION_PRICE_ID, st.SAY_DO_ID, st.BOFA_ID, st.PRICE_ID, st.COLUMNS_ID)]
    assert order == sorted(order)
    # The notes the lookback rewrites are in the price card, under its chart, and the
    # study's caveat leads that card.
    price = page.split(f'data-card="{st.PRICE_ID}"')[1].split("</section>")[0]
    assert price.index(s.STUDY_LEAD[:20]) < price.index(f'<div id="{st.PRICE_ID}">') \
        < price.index('id="notes"')
    assert "Context, not signal" in s.STUDY_LEAD and s.STUDY_NOTE.endswith("Context, not signal.")
    assert s.day(pd.Timestamp("2026-12-03")) == "Dec 3, 2026"
    assert s.month(pd.Timestamp("2026-11-30")) == "Nov 2026"
    # Nothing but the two lookback charts is drawn before its card shows.
    script = page.split("var GRID =")[1]
    assert script.count("Plotly.newPlot(") == 2 and "drawShown();\n}})();".replace("}}", "}") in page
    assert "nav.sites { flex-wrap: nowrap; overflow-x: auto;" in page and st.NAV_JS in page
    assert st.NAV_JS not in page.split("<body>")[1].split("<script")[0]


def test_the_menu_closes_on_a_help_list_of_what_each_page_is():
    """The entries' title attributes show on hover alone; the "?" list says the same to a
    phone and a keyboard. The consensus pages run the row's script too."""
    import consensus_page
    from components import news_failure as nf
    row = st.site_nav(st.CURRENT)
    assert row.count('class="navhelp" popovertarget="nav-help"') == 1
    assert 'id="nav-help" class="navtip" popover="hint"' in row
    assert row.count("<dt>") == len(st.SITES) + 1
    for name, _ in st.SITES:
        assert f"<dt>{name}</dt><dd>{html.escape(st.SITE_TITLES[name])}</dd>" in row
    assert "nav.sites .navhelp" in st.base_css() and "getElementById('nav-help')" in st.NAV_JS
    nav = consensus_page._nav()
    assert nav.endswith(f"<script>{st.NAV_JS}</script>") and nav.count('class="navhelp"') == 1
    # The Dash copy lists the private pages too, and carries the popover as data-*.
    kids = nf.site_nav().children.children
    tip = kids[-1]
    assert getattr(kids[-2], "data-popovertarget") == tip.id == st.NAV_HELP_ID
    assert len(tip.children.children) == 2 * (len(st.SITES) + 1 + len(nf.PRIVATE_SITES))


def test_the_meisler_price_and_index_blocks_take_a_whole_row():
    """Six and a half years of weekly bars is cramped in half a card."""
    from components import meisler_card as mc
    from components import sentiment_static as ss

    card = ss._meisler_card(mc.BLOCKS + mc.SCORED_BLOCKS)

    for name in mc.BLOCKS + mc.SCORED_BLOCKS:
        cls = "plot wide" if name in mc.WIDE_BLOCKS else "plot"
        assert f'<div class="{cls}" data-half="{name}">' in card
    assert set(mc.WIDE_BLOCKS) == {"price", "calls"}
    assert 'class="plot wide"' not in ss._naaim_card()


def test_a_wide_block_is_drawn_taller_off_a_phone():
    """Across the whole card, a chart at its half-width height is long and low."""
    from components import meisler_card as mc

    page = st.render(_reads(), COLORS, PALETTE, clientside_js="")

    assert "el.classList.contains('wide') && !PHONE" in page
    assert f"height: {mc.WIDE_HEIGHT} " in page
    assert mc.WIDE_HEIGHT > 290
