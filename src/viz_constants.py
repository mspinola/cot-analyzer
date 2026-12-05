"""
viz_constants.py

App-layer visual constants: colors and Dash style dicts. Kept out of the data
layer (cotmetrics.constants) so the metrics package carries no presentation
config. Imported by the Dash pages/components as `import viz_constants as vc`.
"""

import cotmetrics.constants as const
import cotmetrics.models as models

# ── the app-wide positioning model ────────────────────────────────────────────
#
# There is one knob here, not two. A model binds a basis to a gate, so "which basis do
# I plot" and "which rule decides a setup" are the same question asked from two ends
# (two models share the OI-normalized basis now, and the basis still follows the model
# rather than being chosen on its own). Offering them as separate controls
# would let the Home page call something a setup while the Analysis page disagreed,
# which is the inconsistency this whole line of work set out to remove.
#
# So the selector names the *model*, and the basis follows. Panel titles still say
# "Raw" or "% of OI", because there the reader wants to know which series is drawn.
MODEL_BOTH = "both"
# The real models, and the models plus the chart-only comparison view.
MODEL_CHOICES = tuple(m.key for m in models.MODELS)
MODEL_VIEW_CHOICES = MODEL_CHOICES + (MODEL_BOTH,)

# The full identity on the label: legs and band, not just the family. With three
# models, two of them one gate or one band apart, a bare "NPF" no longer says which
# rule is deciding the verdicts on screen (requested 2026-08-28; the labels were short
# forms before that). Built from the models so the numbers cannot drift from the gates;
# Raw PF is the one whose title ("Raw 3-leg 95/5") is not the app's name for it, so its
# label is assembled rather than taken, from `gate_label` and never `gate`: the books'
# CLS / CS notation is a spec name, not something a screen shows.
MODEL_LABELS = {
    models.RAW_PF.key:
        f"Raw PF {models.RAW_PF.gate_label} {models.RAW_PF.high}/{models.RAW_PF.low}",
    models.NPF.key: models.NPF.title,
    models.NPF_CLS_95_5.key: models.NPF_CLS_95_5.title,
    MODEL_BOTH: "Both",
}

MODEL_TOOLTIPS = {
    models.RAW_PF.key: f"{models.RAW_PF.title} — net contracts, all three legs",
    models.NPF.key: f"{models.NPF.title} — net / open interest, Commercial and Non-Reportable only",
    models.NPF_CLS_95_5.key: f"{models.NPF_CLS_95_5.title} — net / open interest, all three legs, tight band",
    MODEL_BOTH: "Draws both bases on one axis. Verdicts fall back to Raw PF.",
}


def resolve_model_view(value):
    """A stored selector value -> (model, is_overlay).

    MODEL_BOTH is presentation only: it draws the two bases side by side so the drift
    the normalization removes is visible rather than remembered. get_symbols_data never
    sees it, and no gate can be derived from it, so it resolves to the model whose basis
    the overlay draws as its solid baseline series.
    """
    if value == MODEL_BOTH:
        return models.for_basis(const.BASIS_RAW), True
    return models.resolve(value), False


# ── the three Legacy-report legs, named as the CFTC names them ─────────────────
#
# The Legacy report has exactly three categories, so the mapping is one-to-one:
# Commercial, Non-Commercial, Nonreportable Positions. The CMR-era aliases the app
# grew up on (Large Specs, Small Traders, Smart Money, Dumb Money) are interpretive
# claims about how each group behaves, not what the CFTC calls them; they survive in
# tooltips and the About glossary as aliases, never as a label. "Non-Reportable" is
# spelled the way the Disaggregated / TFF page already spells its residual leg
# (`cotmetrics.categories`), so one reader sees one spelling across every report.
#
# Three forms, because the surfaces differ: a legend or grid header names the category
# (singular), prose names the group (plural, "Commercials are ..."), and the dense grid
# and email columns use the CFTC's own column prefixes, which is what a reader meets if
# they ever open the raw CFTC file. Every page reads these; nothing spells a leg name
# on its own. `models` keys the two speculator legs; the Commercial leg has no model key
# because no gate ever omits it.
LEG_COMM = "comm"

LEG_LABELS = {
    LEG_COMM: "Commercial",
    models.LEG_LARGE: "Non-Commercial",
    models.LEG_SMALL: "Non-Reportable",
}

LEG_SHORT = {
    LEG_COMM: "Comm",
    models.LEG_LARGE: "NonComm",
    models.LEG_SMALL: "NonRept",
}

# The same labels in palette-slot order (viz_config.PALETTE_SLOTS: 0 Commercial,
# 1 Non-Commercial, 2 Non-Reportable), for the chart code that indexes `palette[n]`.
LEG_LABELS_BY_SLOT = (LEG_LABELS[LEG_COMM], LEG_LABELS[models.LEG_LARGE],
                      LEG_LABELS[models.LEG_SMALL])
LEG_SHORT_BY_SLOT = (LEG_SHORT[LEG_COMM], LEG_SHORT[models.LEG_LARGE],
                     LEG_SHORT[models.LEG_SMALL])

# ── prose that has to agree with the active gate ──────────────────────────────
#
# The positioning tooltips used to be one fixed set of sentences describing the Raw PF
# three-leg gate: "Commercials are heavily accumulated near their historical max, while
# Speculators are heavily distributed". That is false under NPF, whose CS gate does not
# read the Non-Commercial leg at all -- and it was already false for equity index
# contracts under either model, since those gate on Commercials alone and their
# speculator legs may sit anywhere. Generating the sentence from the model closes both
# gaps at once and stops a third opening the next time a model is added.

LEG_NAMES = {
    LEG_COMM: "Commercials",
    models.LEG_LARGE: "Non-Commercials",
    models.LEG_SMALL: "Non-Reportables",
}


def _join(names):
    """Comma-and list. Two names get "A and B", three get "A, B and C"."""
    if len(names) < 3:
        return " and ".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def setup_legs(model, is_equity=False):
    """The speculator legs this gate actually requires, as a list of display names.

    Empty is the meaningful case rather than an error: equities gate on the Commercial
    leg alone, so any sentence about speculator positioning would be inventing a
    condition the setup never checked.
    """
    if is_equity:
        return []
    return [LEG_NAMES[leg] for leg in model.spec_legs if leg in LEG_NAMES]


def setup_leg_phrase(model, is_equity=False):
    """The required speculator legs named in prose, or None if the gate requires none."""
    names = setup_legs(model, is_equity)
    return _join(names) if names else None


def positioning_tooltip(state, model, is_equity=False):
    """Plain-language reading of a row's setup state under the model that produced it.

    Every threshold in the text comes off the model, so the numbers can never describe
    one gate while the badge came from another.
    """
    near = const.SETUP_NEAR_WIDTH
    names = setup_legs(model, is_equity)
    legs = _join(names)
    # "both" only when there are two legs to be both of, and "at least one of" only when
    # there is more than one to choose from. A gate with a single leg reads plainly.
    every = f"{legs} are {'both ' if len(names) == 2 else ''}"
    anyone = f"{'at least one of ' if len(names) > 1 else ''}{legs}"
    # Said once here rather than in four branches. It is the correction that matters
    # most: the old copy asserted speculator crowding on rows where no speculator leg
    # was consulted.
    eq_note = (" Speculator positioning does not gate equity index setups, so it is not "
               "part of this reading.") if is_equity else ""

    if state == const.SETUP_BULL:
        spec = (f", while {every}at or below {model.low}" if names else "")
        return (f"Positioning has reached a bullish extreme. Commercials are heavily "
                f"accumulated at or above {model.high} on the 0-100 index{spec}, "
                f"signaling a strong potential floor or upcoming rally.{eq_note}")
    if state == const.SETUP_BEAR:
        spec = (f", while {every}at or above {model.high}" if names else "")
        return (f"Positioning has reached a bearish extreme. Commercials are heavily "
                f"distributed at or below {model.low} on the 0-100 index{spec}, "
                f"signaling a strong potential ceiling or upcoming drop.{eq_note}")
    if state == const.SETUP_NEAR_BULL:
        spec = (f", with {anyone} also within {near} points of its own extreme"
                if names else "")
        return (f"Positioning is approaching a bullish extreme. Commercials are within "
                f"{near} points of {model.high}{spec}, indicating a potential floor or "
                f"rally may be on the horizon.{eq_note}")
    if state == const.SETUP_NEAR_BEAR:
        spec = (f", with {anyone} also within {near} points of its own extreme"
                if names else "")
        return (f"Positioning is approaching a bearish extreme. Commercials are within "
                f"{near} points of {model.low}{spec}, indicating a potential ceiling or "
                f"drop may be on the horizon.{eq_note}")
    tail = (f" across {_join([LEG_NAMES[LEG_COMM]] + names)}" if names
            else " in Commercial positioning")
    return (f"Positioning is within normal historical bounds. No extreme structural "
            f"alignment detected{tail}.{eq_note}")


# The basis vocabulary stays for the plot internals: which series a panel draws, and
# what its title says. Those are per-panel facts, below the level the model selects at.
BASIS_BOTH = MODEL_BOTH
BASIS_LABELS = {
    const.BASIS_RAW: "Raw",
    const.BASIS_OI_NORM: "% of OI",
    BASIS_BOTH: "Both",
}

# The OI-normalized line in an overlay, and the band between the two.
#
# The overlay draws the same series (Commercials) twice, so the second line can't take
# another palette slot — every one of the five already means something (Commercial,
# Non-Commercial, Non-Reportable, Price, Open Interest) and blue/yellow in particular
# would read as Non-Commercial/Non-Reportable. A fixed color doesn't work either:
# magenta collides with Cyberpunk's own #FF007F. So it's derived as a lighter tint of the Commercials color,
# which stays correct for every palette.
# "dash" over "dot": the two bases track each other closely most of the time, and a
# dotted 1px line gets absorbed into the solid one wherever they nearly coincide.
# "longdash" reads better zoomed in but approaches solid at the default multi-year
# range, where its segments outrun the per-point spacing.
BASIS_OVERLAY_DASH = "dash"
BASIS_OVERLAY_TINT = 0.45  # blend toward white; 0 = unchanged, 1 = white

# Disaggregated / TFF category colours, DERIVED from the five-slot palette rather than
# added to it.
#
# Same problem and same answer as the overlay above. A palette is exactly five colours
# and each one already means something; the Disaggregated and TFF reports each split
# the board into five trader categories, which with price and open interest would need
# seven. Widening the palette is not available either: the real one lives in the private
# cotmetrics-config repo and every existing page assumes five slots.
#
# So categories map onto the three positioning slots by what they ARE, and the second
# category sharing a slot is a lighter tint plus a dashed line. Slot 0 is the
# hedging/intermediary side, slot 1 the speculative side, slot 2 the residual side. That
# reading holds in both reports, which is why one map covers them: Producer/Merchant and
# Dealer are the natural shorts, Managed Money and Leveraged Funds are the speculative
# leg the legacy report pools into Non-Commercial, and Other Reportable sits beside the
# sub-threshold residual in both.
#
# The tint never carries the distinction alone — each shared slot also differs in dash —
# because at Solarized's tighter spacing a 0.45 tint of #dc322f and #dc322f itself are
# close enough to lose against a busy background.
# The sibling is derived by lightening OR darkening, chosen by the base colour's
# luminance. A single direction does not work across the shipped palettes.
#
# Lightening a near-saturated colour only moves the channels that are not already
# maxed. Slot 2 is yellow in most palettes, so #ffff00 lightened becomes #ffff4c:
# red and green cannot go up, only blue moves, and both lines still read as plain
# yellow. That is what made Other Reportable and Non-Reportable near-indistinguishable.
# Darkening moves all three channels and preserves the hue, so yellow reads as olive.
#
# Measured over all five shipped palettes and both reports, this rule takes the worst
# sibling-pair separation from 93 to 156 on a weighted-RGB distance. Only four colours
# across all five palettes are bright enough to be darkened, and each keeps at least
# 4.0:1 contrast against the #1a1a1a plot background (WCAG asks 3:1 for graphics), so
# nothing gets darkened into the background.
CATEGORY_TINT_LIGHTEN = 0.50
CATEGORY_TINT_DARKEN = 0.40
# Above this relative luminance, lightening has too little room left to be legible.
CATEGORY_BRIGHT_LUMINANCE = 0.40

# Two exceptions to "derived from the three positioning slots", both made on 2026-12-05
# after the derived colours were read off a live Bitcoin TFF panel as "light blue on
# blue" and "puke brown":
#
# Asset Manager is a FIXED orange. As the lightened sibling of Leveraged Funds it put
# the two largest TFF categories, which sit on opposite sides of nearly every financial
# market, in two blues. Orange against blue is the standard colour-blind-safe pair.
# The exact orange was picked by measurement: on the weighted-RGB distance
# plot_colors.color_separation uses, #FF8000 keeps at least 126 from every other
# category of either report in all five shipped palettes (its worst is Solarized's dark
# gold Non-Reportable, then 136 against Muted's), where #FF8C1A dropped to 103 against
# Muted's gold Non-Reportable.
CATEGORY_FIXED_ORANGE = "#FF8000"
# Swap Dealers takes the same orange in the Disaggregated report, for the same reason:
# as the lightened sibling of Producer/Merchant it was a pale pink beside a red, and in
# the markets where swap dealers carry the short side (gold) that pink was most of the
# panel. One fixed colour rather than two because no hue is free in every shipped
# palette (Cyberpunk alone spends pink, cyan, purple and orange), the two categories
# never share a panel (a market is in one report or the other), and every separation
# measured for the orange carries over unchanged.

# Other Reportable takes the palette's sixth slot. As the darkened sibling of a yellow
# Non-Reportable it rendered olive. The sixth slot (Volatility elsewhere) is chosen per
# palette to be distinct from that palette's own other five, and no category panel
# draws volatility, so it is free here. The one palette whose sixth colour is itself an
# orange (Cyberpunk) would collide with Asset Manager, so there Other Reportable falls
# back to the old sibling of slot 2, which in that palette is a light purple, not olive.
# The fallback keys on the fixed orange in BOTH reports, so Other Reportable is one
# colour per palette whichever report is showing.
CATEGORY_ACCENT_SLOT = 5
CATEGORY_ACCENT_FALLBACK = (2, True)
CATEGORY_ACCENT_MIN_SEPARATION = 140

# A slot is a palette index, or a fixed hex colour for a category that owns one. The
# second field says whether this category is the derived sibling on that slot rather
# than the base colour.
CATEGORY_PALETTE_MAP = {
    "disagg": {
        "producer_merchant": (0, False),
        "swap": (CATEGORY_FIXED_ORANGE, False),
        "managed_money": (1, False),
        "other_reportable": (CATEGORY_ACCENT_SLOT, False),
        "nonreportable": (2, False),
    },
    "tff": {
        "dealer": (0, False),
        "asset_manager": (CATEGORY_FIXED_ORANGE, False),
        "leveraged": (1, False),
        "other_reportable": (CATEGORY_ACCENT_SLOT, False),
        "nonreportable": (2, False),
    },
}

# Which categories get the banded fill under a net panel; a report not named here
# shades all of them. With five bands the panel read as a stacked chart of blended
# colours, so each report shades only the categories that carry its positioning and
# leaves the residual ones (Other Reportable, Non-Reportable, and TFF's intermediary)
# readable as lines on top. net_bands still does the geometry, so shaded categories
# never blend in the weeks they share a side.
#
# TFF shades its two headline categories, which are almost always on opposite sides
# of zero, so each band is in effect that category filled to zero. Disaggregated has
# no such pair: Managed Money is the speculative side, but the other side is split
# between Producer/Merchant and Swap Dealers and which one dominates varies by market
# (swap dealers in gold, producers in grains and energy), so it shades all three.
CATEGORY_BAND_KEYS = {
    "tff": ("asset_manager", "leveraged"),
    "disagg": ("producer_merchant", "swap", "managed_money"),
}
CATEGORY_TINT_DASH = "dash"

# Diverging pair for the index-change columns: rose over the window, or fell.
#
# Fixed rather than drawn from the palette, because this encodes polarity, not
# identity. Reusing a categorical slot would say "this bar is Producer/Merchant" when
# it means "this went down". Teal and orange rather than the red/green a trading chart
# reaches for by reflex: red/green is the worst pair for the commonest colour-vision
# deficiency, and a positioning index rising is not a profit, so the P&L connotation
# was never owed. Both are already in the Solarized set at the foot of this file.
#
# Checked with the dataviz validator against the #1a1a1a surface rather than by eye:
# CVD separation deutan dE 14.8 and tritan 33.3 against a target of 8, normal-vision
# dE 27.2, both inside the lightness band and over the chroma floor, both above 3:1
# contrast. All five checks pass.
# Spelled out rather than referencing SOLARIZED_DARK_CYAN / _ORANGE, which are defined
# at the foot of this file and so are not bound yet at this point in the module.
CATEGORY_DIVERGING_UP = "#2aa198"    # SOLARIZED_DARK_CYAN
CATEGORY_DIVERGING_DOWN = "#cb4b16"  # SOLARIZED_DARK_ORANGE

# Strength of the banded fill under the net-position lines (category_traces.net_bands).
# Chosen by eye against the two ends: at 0.18 the thin bands (a category that briefly
# dips inside its neighbour) were too faint to find, and at 0.55 the panel read as a
# stacked chart, where band thickness means size. Here it means only how far a category
# reaches beyond the next one in, so the fill must stay subordinate to the lines.
CATEGORY_BAND_ALPHA = 0.35

# How the page arranges the categories.
LAYOUT_OVERLAY = "overlay"
LAYOUT_FACET = "facet"
LAYOUT_CHOICES = (LAYOUT_OVERLAY, LAYOUT_FACET)
LAYOUT_LABELS = {
    LAYOUT_OVERLAY: "Overlay",
    LAYOUT_FACET: "Small multiples",
}
CATEGORY_PRICE_SLOT = 3
CATEGORY_OI_SLOT = 4

# Which plots the basis control applies to, and why it does not apply to the rest, now
# live on the plot itself in components.plot_registry as `basis_aware` and
# `invariant_note`. They moved for the same reason they were pulled out of the pages:
# a plot that counts as basis-aware in one place but not another is a bug waiting to
# happen, and a plot's own spec is the last place left where that can disagree.

NO_OVERLAY_NOTE = "different units, can't overlay"
NO_BASIS_PLOTS_NOTE = "no basis-dependent plots selected"

# The band spans the two Commercials lines, so it's washed in the Commercials hue
# rather than a neutral grey. Grey belongs to Open Interest, which is this plot's
# secondary series and rides its own axis, so it can cross the band anywhere.
BASIS_DIVERGENCE_ALPHA = 0.18

# Colour weights for the positioning-index ramp, faintest to strongest.
#
# The approach step is deliberately quiet: it should read as a hint that something is
# drifting toward a gate, not as a signal competing with the gate itself. It still sits
# above DIM_TEXT's 0.35 white so "approaching" never looks quieter than "neutral".
INDEX_RAMP_ALPHA_APPROACH = 0.5

# Background wash past the gate, as an 8-digit-hex alpha suffix. One value, not a
# gradient: a setup is binary, so (97, 3, 5) and (100, 0, 0) must render identically.
INDEX_WASH = "30"  # ~19%

# Index momentum labels.
#
# The metric is `index - index.shift(MOMENTUM_PERIOD)`: a *point* change on the 0-100
# positioning index over that many weekly reports. It was previously labelled "WoW ROC"
# everywhere, which was wrong twice: the horizon is MOMENTUM_PERIOD weeks, not one, and
# a point difference is not a rate of change. On Gold at 2026-07-14 the column read -8
# (the 6-week change) while the actual week-over-week move was +7, so the label sent the
# direction the wrong way.
#
# Built from the constant so the two cannot drift apart again: change MOMENTUM_PERIOD
# and every label follows.
MOMENTUM_LABEL = f"{const.MOMENTUM_PERIOD}W Index Change"
MOMENTUM_UNIT_PHRASE = (
    f"change in the 0-100 positioning index over the last {const.MOMENTUM_PERIOD} "
    f"weekly reports, in index points"
)

# Figure chrome, in pixels. The top margin holds the title, legend and rangeselector
# (positioned above the plot area); the bottom holds the x-axis labels. This is fixed
# per figure and does NOT scale with row count.
#
# The mobile value exists because 200px of chrome is a third of a phone screen per
# figure, and the modebar the desktop margin also clears is not drawn there. It stays
# above 150 because the legend wraps to more rows on a narrow figure and stacks
# upward from 70px over the plot area toward the title; 160 held the worst measured
# case (six legend items on the Disagg/TFF panels). Consumed only through
# plot_layout.plot_margin_top(), never read beside PLOT_MARGIN_TOP directly, so the
# height arithmetic and the margin cannot disagree within one figure.
PLOT_MARGIN_TOP = 200
PLOT_MARGIN_TOP_MOBILE = 160
PLOT_MARGIN_BOTTOM = 50
PLOT_ROW_GAP = 80  # target gap between subplot rows

TEXT_COLOR = "#ABB8C9"
BRIGHTER_TEXT_COLOR = "#E2E8F0"
HOVER_TEXT_COLOR = "#FFFFFF"
BACKGROUND_COLOR = "#1a1a1a"
BLUE_BACKGROUND = "#375a7f"
GRID_COLOR = "rgba(55, 100, 100, 0.2)"
EMPTY_COLOR = 'rgba(0, 0, 0, 0)'

SOLARIZED_DARK_BASE03 = '#002b36'
SOLARIZED_DARK_BASE02 = '#073642'
SOLARIZED_DARK_BASE01 = '#586e75'
SOLARIZED_DARK_BASE00 = '#657b83'
SOLARIZED_DARK_BASE0 = '#839496'
SOLARIZED_DARK_BASE1 = '#93a1a1'
SOLARIZED_DARK_BASE2 = '#eee8d5'
SOLARIZED_DARK_BASE3 = '#fdf6e3'
SOLARIZED_DARK_YELLOW = "#b58900"
SOLARIZED_DARK_ORANGE = "#cb4b16"
SOLARIZED_DARK_RED = "#dc322f"
SOLARIZED_DARK_MAGENTA = "#d33682"
SOLARIZED_DARK_VIOLET = "#6c71c4"
SOLARIZED_DARK_BLUE = "#268bd2"
SOLARIZED_DARK_CYAN = "#2aa198"
SOLARIZED_DARK_GREEN = "#859900"
SOLARIZED_DARK_BACKGROUND_COLOR = SOLARIZED_DARK_BASE03
SOLARIZED_DARK_TEXT = SOLARIZED_DARK_BASE2
SOLARIZED_DARK_BRIGHTER_TEXT = SOLARIZED_DARK_BASE3
TEXT_COLOR = SOLARIZED_DARK_TEXT
BRIGHTER_TEXT_COLOR = SOLARIZED_DARK_BRIGHTER_TEXT
BLUE_BACKGROUND = SOLARIZED_DARK_BACKGROUND_COLOR
GRID_COLOR = SOLARIZED_DARK_BASE03

label_style = {
    'color': TEXT_COLOR,
    'fontSize': '0.85rem',
    'marginRight': '5px',
    'marginBottom': 0,
}

hr_style = {
    'display': 'flex',
    'alignItems': 'center',
    'fontSize': '0.8rem',
    'color': BRIGHTER_TEXT_COLOR,
    'backgroundColor': TEXT_COLOR,
    'height': '1px',
    'border': 'none',
    'opacity': '0.5',
    'marginTop': '10px',
    'marginBottom': '30px',
    'width': '95%',
    'marginLeft': 'auto',
    'marginRight': 'auto',
}

button_style = {
    'height': '38px',
    'display': 'flex',
    'alignItems': 'center',
    'backgroundColor': BACKGROUND_COLOR,
    'color': BRIGHTER_TEXT_COLOR,
    'borderColor': BRIGHTER_TEXT_COLOR,
    'border': '1.5px solid TEXT_COLOR',
    'fontSize': '0.8rem',
    'textAlign': 'center',
    'width': '100%',
    'maxWidth': '200px',
}
