"""Where each category of a report is counted in the Legacy report, market by market.

The Legacy report asks whether a firm hedges a business in this market; the category
reports ask what kind of firm it is. So "Commercial" is dealers alone in one market
and dealers plus asset managers in the next, and a Commercial extreme means a
different crowd in each. This panel is the lookup: one row per market, one column per
category, each cell the share of that category's weekly moves that land in Legacy
Commercial (`cotmetrics.categories.legacy_commercial_share`, which owns the fit).

Coloured by the two Legacy groups' own colours, so the panel reads against the Net
Positions panels without a key: a cell in the Commercial colour is a category the
Legacy report counts as Commercial there. A market whose split does not hold from
week to week is drawn grey, with its numbers, since a confident colour on it would be
invented precision.

Store-free: it draws the rows `CotIndexer.get_legacy_commercial_shares` returns.
"""

import cotmetrics.categories as categories
import plotly.graph_objects as go

import viz_constants as vc
from components.plot_colors import hex_to_rgba

# Windows offered, in weekly reports; None is every report the two share.
WINDOW_ALL = "all"
WINDOW_CHOICES = ((WINDOW_ALL, "All history"), ("520", "10 years"), ("260", "5 years"),
                  ("156", "3 years"), ("104", "2 years"))
DEFAULT_WINDOW = WINDOW_ALL

FIT_LABEL = "Explained"
ROW_HEIGHT = 22
TOP_MARGIN = 96
SELECTED_MARK = "▸ "
UNRELIABLE_ALPHA = 0.10


def window_weeks(value):
    """The control's value as a report count, None for the whole history."""
    if value in (None, "", WINDOW_ALL):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def window_label(value):
    return dict(WINDOW_CHOICES).get(value or WINDOW_ALL, "All history")


def category_columns(report):
    """(key, label) for the reportable categories, in report order."""
    return [(s.key, s.label) for s in categories.categories_for(report)
            if s.key != categories.NONREPORTABLE_KEY]


def fixed_split(rows, report, tol=1e-3):
    """A caption above the grid, when every market has the same exact split.

    The Disaggregated report is cut from the Legacy one by definition: Commercial is
    Producer/Merchant plus Swap Dealers in every market, and the fit says so to the
    contract. The grid still draws (the sentence alone replaced it once and read as
    a blank panel); this names the one fact its identical rows show. None when the
    split varies or is not exact, which is the Traders in Financial Futures case.
    """
    cols = category_columns(report)
    if not rows:
        return None
    first = [rows[0]["shares"].get(k) for k, _ in cols]
    if any(v is None or min(abs(v), abs(v - 1)) > tol for v in first):
        return None
    for r in rows:
        if r["fit"] < 1 - tol:
            return None
        if any(abs((r["shares"].get(k) or 0) - v) > tol for (k, _), v in zip(cols, first)):
            return None
    inside = [label for (_, label), v in zip(cols, first) if v > 0.5]
    outside = [label for (_, label), v in zip(cols, first) if v <= 0.5]
    comm, non_comm = vc.LEG_LABELS_BY_SLOT[0], vc.LEG_LABELS_BY_SLOT[1]
    return (f"In the {categories.REPORT_LABELS[report]} report the split is fixed and "
            f"the same in every market: Legacy {comm} is {' plus '.join(inside)}; "
            f"Legacy {non_comm} is {' plus '.join(outside)}. Checked on all "
            f"{len(rows)} markets, exact to the contract.")


def _header(label):
    """A category's name broken at its one natural break, for a narrow column."""
    for sep in ("/", " "):
        if sep in label:
            head, tail = label.split(sep, 1)
            return f"{head}{sep.strip()}<br>{tail}"
    return label


def _row_label(row, selected):
    name = f"{SELECTED_MARK}<b>{row['name']}</b>" if row["name"] == selected else row["name"]
    return (f'{name}  <span style="color:{vc.TEXT_COLOR};font-size:10px">'
            f'{row["asset_class"]}</span>')


def build_split_figure(rows, report, palette, selected=None, window=None):
    """The heatmap: markets down, categories across, plus how well the split fits.

    `rows` is what `CotIndexer.get_legacy_commercial_shares` returns. The first row
    is drawn at the top. `selected` names the market the page is on, which is marked.
    """
    cols = category_columns(report)
    # Two-line headers, so they stay level at a phone's width instead of slanting.
    x = [_header(label) for _, label in cols] + [FIT_LABEL]
    # Plotly draws the first y at the bottom.
    ordered = list(reversed(rows))
    y = [_row_label(r, selected) for r in ordered]

    solid_z, grey_z, grey_text, hover = [], [], [], []
    for r in ordered:
        shares = [r["shares"].get(key) for key, _ in cols]
        span = f"{r['start']:%Y-%m-%d} to {r['end']:%Y-%m-%d}, {r['weeks']} reports"
        fit = f"{r['fit']:.0%}"
        if r["reliable"]:
            solid_z.append(shares + [None])
            grey_z.append([None] * len(cols) + [0.0])
            grey_text.append([""] * len(cols) + [fit])
        else:
            solid_z.append([None] * len(x))
            grey_z.append([0.0] * len(x))
            grey_text.append([("" if v is None else f"{v:.2f}") for v in shares] + [fit])
        note = "" if r["reliable"] else "<br>split does not hold week to week"
        hover.append(
            [f"{r['name']}, {label}: {'n/a' if v is None else format(v, '.0%')} "
             f"counted as Commercial<br>{span}{note}"
             for (_, label), v in zip(cols, shares)]
            + [f"{r['name']}: the split explains {fit} of Commercial's weekly "
               f"moves<br>{span}"])

    commercial, non_commercial = palette[0], palette[1]
    fig = go.Figure()
    fig.add_trace(go.Heatmap(
        z=solid_z, x=x, y=y, zmin=0, zmax=1, xgap=2, ygap=2,
        colorscale=[[0, non_commercial], [0.5, vc.BACKGROUND_COLOR], [1, commercial]],
        texttemplate="%{z:.2f}", textfont=dict(size=11, color=vc.BRIGHTER_TEXT_COLOR),
        customdata=hover, hovertemplate="%{customdata}<extra></extra>",
        hoverongaps=False,
        colorbar=dict(
            thickness=10, len=0.6, tickvals=[0, 0.5, 1],
            ticktext=[vc.LEG_LABELS_BY_SLOT[1], "split", vc.LEG_LABELS_BY_SLOT[0]],
            tickfont=dict(size=10))))
    grey = hex_to_rgba(vc.TEXT_COLOR, UNRELIABLE_ALPHA)
    fig.add_trace(go.Heatmap(
        z=grey_z, x=x, y=y, zmin=0, zmax=1, xgap=2, ygap=2, showscale=False,
        colorscale=[[0, grey], [1, grey]], text=grey_text, texttemplate="%{text}",
        textfont=dict(size=11, color=vc.TEXT_COLOR),
        customdata=hover, hovertemplate="%{customdata}<extra></extra>",
        hoverongaps=False))

    title = (f"Share counted as Legacy {vc.LEG_LABELS_BY_SLOT[0]}"
             f"<br><sup>{categories.REPORT_LABELS[report]}, "
             f"{window_label(window).lower()}</sup>")
    fig.update_layout(
        title=dict(text=title, x=0.5, xanchor="center", yref="container", y=0.955,
                   yanchor="top", font=dict(color=vc.BRIGHTER_TEXT_COLOR, size=14)),
        template="plotly_dark", paper_bgcolor=vc.BACKGROUND_COLOR,
        plot_bgcolor=vc.BACKGROUND_COLOR, font=dict(color=vc.TEXT_COLOR),
        height=TOP_MARGIN + 14 + ROW_HEIGHT * max(len(rows), 1),
        margin=dict(l=190, r=20, t=TOP_MARGIN, b=14))
    fig.update_xaxes(side="top", showgrid=False, tickfont=dict(size=11), tickangle=0,
                     fixedrange=True)
    fig.update_yaxes(showgrid=False, tickfont=dict(size=11), fixedrange=True)
    return fig
