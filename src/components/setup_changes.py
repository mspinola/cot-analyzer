"""Which setups came and went between the last two COT reports.

The CFTC publishes twice a week since 2026-12-16, so a market can reach its gate in one
report and be gone two days later. The setup cards show only where each market is now;
this names the ones that dropped out and the ones that are new.

The comparison is always with the report published just before the one on the page:

* Wednesday to Friday, the last Friday report against Monday's snapshot.
* from Friday, Monday's snapshot against the new Friday report. That snapshot is no
  longer a row of the weekly frame by then, so it is read back through
  `controls.midweek_index`, which scores it exactly as it was scored on Wednesday.
* on the Friday-reports view, one Friday report against the one before it.
"""
import urllib.parse
from collections import namedtuple
from datetime import datetime

import cotmetrics.cadence as cadence
import cotmetrics.constants as const
import cotmetrics.models as models
import pandas as pd
from cotmetrics.indexer import get_indexer
from dash import html

import viz_constants as vc
from components import controls
from components.signal_cards import tier_of

#: One market on one report: its date, its setup state and the three index legs.
Reading = namedtuple("Reading", "date setup comm lrg sml")

#: One market whose setup state moved. `legs` are the ones that moved it.
Change = namedtuple("Change", "asset before after legs")

_LEGS = (("comm", vc.LEG_COMM), ("lrg", models.LEG_LARGE), ("sml", models.LEG_SMALL))

#: What a state is called mid-sentence.
_STATE_WORDS = {
    const.SETUP_BULL: "a bull setup",
    const.SETUP_BEAR: "a bear setup",
    const.SETUP_NEAR_BULL: "approaching a bull setup",
    const.SETUP_NEAR_BEAR: "approaching a bear setup",
    const.SETUP_NONE: "not near a setup",
}


def _reading(day, values, model, is_equity):
    """A Reading from raw leg values, or None without a Commercial index."""
    comm, lrg, sml = (None if v is None or pd.isna(v) else float(v) for v in values)
    if comm is None:
        return None
    return Reading(pd.Timestamp(day).strftime("%Y-%m-%d"),
                   model.setup_state(comm, lrg, sml, is_equity), comm, lrg, sml)


def last_two(frame, midweek, model, lookback, is_equity):
    """`(before, now)` for one market: the newest report and the one just before it.

    `frame` is the market's weekly frame and `midweek` its mid-week readings that are not
    rows of that frame, or None. Either element is None when there is nothing to read.
    """
    if frame is None or frame.empty:
        return None, None
    cols = model.leg_columns(lookback)

    def row(i):
        return _reading(frame.index[i], [frame.iloc[i].get(c) for c in cols],
                        model, is_equity)

    now = row(-1)
    before = row(-2) if len(frame) > 1 else None
    if now is not None and midweek is not None and not midweek.empty:
        between = midweek[midweek.index.strftime("%Y-%m-%d") < now.date]
        if before is not None:
            between = between[between.index.strftime("%Y-%m-%d") > before.date]
        if not between.empty:
            snap = between.sort_index().iloc[-1]
            before = _reading(snap.name, [snap[c] for c in (const.COMMS_IDX, const.LRG_IDX,
                                                            const.SML_IDX)],
                              model, is_equity)
    return before, now


@cadence.cadence_cached(32)
def readings(db_time, lookback, model_key):
    """`{asset: (before, now)}` for every market on the board.

    Cached: the mid-week readings come off the store, one read per market, and nothing
    here moves until a report lands (`db_time`).
    """
    model = models.resolve(model_key)
    indexer = get_indexer()
    out = {}
    for asset_class in indexer.get_asset_classes():
        for asset in indexer.get_assets_for_asset_class(asset_class):
            frame = indexer.get_symbols_data(asset, lookback, model.basis)
            out[asset] = last_two(
                frame, controls.midweek_index(asset, lookback, model.basis, indexer),
                model, lookback, indexer.is_equity(asset))
    return out


def deciding_legs(before, now, model, is_equity):
    """The legs that moved the market across its gate.

    A leg decides when swapping it alone between the two reports changes the verdict on
    whichever side was the setup. When it took several together, the gated legs that
    moved are all named, since no one of them explains it.
    """
    held, other = ((before, now) if before.setup in const.SETUP_FULL_STATES
                   else (now, before))
    gated = [f for f, leg in _LEGS
             if f == "comm" or (not is_equity and leg in model.spec_legs)]
    alone = []
    for f in gated:
        mixed = held._replace(**{f: getattr(other, f)})
        if model.setup_state(mixed.comm, mixed.lrg, mixed.sml, is_equity) != held.setup:
            alone.append(f)
    return tuple(alone or [f for f in gated if getattr(before, f) != getattr(now, f)])


def compare(rows, pairs, model):
    """`(since, changes)`: the date compared against, and every state that moved.

    `rows` are the board rows on show, so a market hidden by the class or tape-bias
    filter is never reported as gone. A market whose last two reports are not the
    board's is left out: its change did not happen between these two reports.
    """
    known = {r["asset"]: pairs[r["asset"]] for r in rows
             if None not in pairs.get(r["asset"], (None, None))}
    if not known:
        return None, []
    latest = max(now.date for _, now in known.values())
    current = {a: p for a, p in known.items() if p[1].date == latest}
    since = max(before.date for before, _ in current.values())
    equity = {r["asset"]: r["is_equity"] for r in rows}
    return since, [
        Change(asset, before, now, deciding_legs(before, now, model, equity[asset]))
        for asset, (before, now) in sorted(current.items())
        if before.date == since and before.setup != now.setup]


def short_day(day):
    """ "Dec 8" from a report date. No zero-padding flag in strftime is portable."""
    d = datetime.strptime(day, "%Y-%m-%d")
    return f"{d.strftime('%b')} {d.day}"


def _number(value):
    return "–" if value is None else f"{round(value)}"


def _moves(change, fields):
    names = dict(_LEGS)
    return ", ".join(
        f"{vc.LEG_SHORT[names[f]]} {_number(getattr(change.before, f))}"
        f"→{_number(getattr(change.after, f))}" for f in fields)


def _chip(change, palette, gone):
    """One market, linked to the page its card links to."""
    state = change.before.setup if gone else change.after.setup
    _, colour = tier_of(state, palette)
    title = (f"{change.asset} was {_STATE_WORDS[change.before.setup]} on "
             f"{short_day(change.before.date)} and is {_STATE_WORDS[change.after.setup]} on "
             f"{short_day(change.after.date)}. {_moves(change, [f for f, _ in _LEGS])}.")
    detail = _moves(change, change.legs)
    if gone and change.after.setup:
        detail += f", now {_STATE_WORDS[change.after.setup]}"
    elif not gone and change.before.setup in const.SETUP_FULL_STATES:
        detail += f", was {_STATE_WORDS[change.before.setup]}"
    return html.A(
        [html.Span(className="setup-change-dot",
                   style={"borderColor": colour,
                          "backgroundColor": "transparent" if gone else colour}),
         html.Span(change.asset, className="setup-change-name"),
         html.Span(detail, className="setup-change-detail")],
        href=f"/oi_alignment?asset={urllib.parse.quote(change.asset)}",
        target="_blank", rel="noopener noreferrer",
        className="setup-change-chip", title=title)


def _line(label, children):
    return html.Div([html.Span(label, className="setup-change-label"),
                     html.Div(children, className="setup-change-items")],
                    className="setup-change-line")


def build(rows, pairs, palette, model, show_near=True):
    """The "changed since the last report" block, or None with nothing to compare."""
    since, changes = compare(rows, pairs, model)
    if since is None:
        return None

    full, near = const.SETUP_FULL_STATES, const.SETUP_NEAR_STATES
    gone = [c for c in changes if c.before.setup in full]
    new = [c for c in changes if c.after.setup in full]
    lines = []
    if gone:
        lines.append(_line("No longer set up", [_chip(c, palette, True) for c in gone]))
    if new:
        lines.append(_line("New setups", [_chip(c, palette, False) for c in new]))
    if not gone and not new:
        lines.append(html.Div("No market reached or left its gate.",
                              className="setup-change-none"))

    # The approaching tier as names only, and only while the page shows that tier. A
    # setup that slid back to approaching is already named above, so it is not repeated.
    if show_near is None or show_near:
        left = [c.asset for c in changes if c.before.setup in near and not c.after.setup]
        joined = [c.asset for c in changes if c.after.setup in near and not c.before.setup]
        parts = [f"{word} {', '.join(names)}"
                 for word, names in (("no longer:", left), ("new:", joined)) if names]
        if parts:
            lines.append(_line("Approaching", html.Span("; ".join(parts),
                                                        className="setup-change-detail")))

    return html.Div(
        [html.Div(f"Changed since the {short_day(since)} report",
                  className="setup-change-title")] + lines,
        className="setup-changes")
