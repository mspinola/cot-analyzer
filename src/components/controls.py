"""The shared control kit: one definition for each control every page rebuilds.

Before this module the Lookback options literal was written out nine times, Model
selectors carried tooltips on three pages and not the other two, the same two-way
global-store sync was pasted per page with two different reconciliations of the
"both" view, and the Target Date week-follow callback existed on four of the five
pages that needed it. One definition each closes the drift; a page that wants the
control differently SIZED still says so, because geometry belongs to the layout
it sits in.

The split mirrors class_filter: a `*_select`/`*_dropdown` builder is called inside
`layout()` (per request, so importing a page still needs no store), and a
`register_*` function is called once at module scope to create the callbacks
(wiring must not run per request). Control ids are unchanged by adoption, so
nothing else that reads them moves.

Builders take `**overrides` merged over the shared kwargs. Semantic fields
(options, value, persistence) have one home here; `style=`, `size=`,
`className=` and friends are the page's business.
"""

import functools
import urllib.parse

import cotmetrics.cadence as cadence
import cotmetrics.models as models
import dash_bootstrap_components as dbc
from dash import Input, Output, State, callback, clientside_callback, dcc, html, no_update
from dash.exceptions import PreventUpdate

import viz_constants as vc

#: The lookback control's values. The public site offers two uniform windows. The two
#: per-market tables are login-gated (docs/design/2026-11-21-public-lookbacks-npf-
#: behind-login.md): "custom" is each market's CmrLookbackWeeks (fitted to reproduce a
#: licensed third-party index), "npf" is NpfLookbackWeeks (the frozen table the NPF
#: research and livebook were validated on). The control's values are deliberately not
#: cotmetrics' family names, so a family name posted to a callback is just unknown.
LOOKBACK_DEFAULT = "52"
PUBLIC_LOOKBACKS = ("26", "52")
GATED_LOOKBACKS = ("custom", "npf")
LOOKBACK_CHOICES = PUBLIC_LOOKBACKS + GATED_LOOKBACKS

#: Control value -> cotmetrics lookback family (the column names, e.g. "Comm CMR Index").
#: The one place the two vocabularies meet.
_FAMILY = {"26": "26", "52": "52", "custom": "CMR", "npf": "NPF"}

_LOOKBACK_LABELS = {"26": "26 Weeks", "52": "52 Weeks",
                    "custom": "Custom", "npf": "NPF research"}

#: The one caption style for a control label. Seven pages already used exactly
#: this dict inline; the H6 variant the chart pages carried was the same idea in
#: different type.
LABEL_STYLE = {**vc.label_style, "fontSize": "0.8rem", "textTransform": "uppercase"}


def label(text, **style_overrides):
    return html.Label(text, style={**LABEL_STYLE, **style_overrides})


def _merged(base, overrides):
    base.update(overrides)
    return base


# ── Lookback ──────────────────────────────────────────────────────────────────

def private_allowed():
    """May THIS request see the private views: the per-market lookbacks, the NPF model
    layer (setup verdicts, setup ages, the OI-normalized basis) and the pages built on
    them? The same gate as every other login-gated view (`local_pages.allowed`): a local
    run, or a browser logged in at /admin. Outside a request (a script, a layout built
    at start-up) the answer is no, unless this is a local run.

    docs/design/2026-11-21-public-lookbacks-npf-behind-login.md, phases 1 and 2."""
    import local_pages
    return local_pages.allowed()


def lookback_allowed():
    """The lookback half of `private_allowed`, kept as its own name so the lookback
    control reads as asking about lookbacks."""
    return private_allowed()


def private_callback(*args, **kwargs):
    """`dash.callback` for a login-gated page: a public request gets PreventUpdate.

    The page's layout already renders nothing for a public visitor, but every callback
    answers on the one shared /_dash-update-component endpoint, so a browser can post to
    one whose components it was never sent. This is that check, once, instead of a line
    at the top of every callback on the page."""
    def decorate(fn):
        @functools.wraps(fn)
        def guarded(*a, **k):
            if not private_allowed():
                raise PreventUpdate
            return fn(*a, **k)
        return callback(*args, **kwargs)(guarded)
    return decorate


def private_page_stub(what):
    """What a gated page's layout shows a public visitor."""
    return html.Div(
        [html.H4(what, style={"color": vc.TEXT_COLOR}),
         html.P(["This view is available to signed-in users. ",
                 html.A("Sign in", href="/admin"), "."],
                style={"color": vc.TEXT_COLOR})],
        className="container py-5", id="private_page_stub")


def lookback_options():
    """The choices this request may see. Called from `layout()`, so per request."""
    keys = LOOKBACK_CHOICES if lookback_allowed() else PUBLIC_LOOKBACKS
    return [{"label": _LOOKBACK_LABELS[k], "value": k} for k in keys]


def lookback_select(control_id, **overrides):
    return dbc.Select(**_merged(dict(
        id=control_id,
        persistence='session',
        options=lookback_options(),
        value=LOOKBACK_DEFAULT,
        className="bg-dark text-white border-secondary",
    ), overrides))


# ── Asset class, one at a time ────────────────────────────────────────────────

def asset_class_select(control_id, classes, value=None, **overrides):
    """One asset class, as a native select. The single-choice twin of
    `class_filter.control`, for a page that shows one market at a time.

    It replaces an inline radio row that listed every class in the header: ten
    options and about 700px of width to hold a single answer. A select states that
    answer and costs the width of the longest class name.

    A native select rather than class_filter's menu with a radio list inside,
    because picking one closes it, which a menu holding form controls does not do,
    and because it is the same control as the Asset Selector it sits beside. It
    carries `value` and `options` like the radio it replaces, under the same id, so
    the callbacks reading and writing that id are untouched and a class persisted
    in the session by the old control is still honoured.
    """
    return dbc.Select(**_merged(dict(
        id=control_id,
        persistence='session',
        options=[{'label': c, 'value': c} for c in classes],
        value=value,
        className="bg-dark text-white border-secondary",
    ), overrides))


def canon_lookback(value):
    """A control value this request may use, else the default. The server-side half of
    the gate: hiding an option is not gating, because every callback answers on the one
    shared /_dash-update-component endpoint and a browser can post any value."""
    if value in PUBLIC_LOOKBACKS:
        return value
    if value in GATED_LOOKBACKS and lookback_allowed():
        return value
    return LOOKBACK_DEFAULT


def resolve(lookback):
    """The cotmetrics lookback family for a control value, gated for this request.

    Every callback that reads `global_lookback_store` (or a page's lookback control)
    calls this first and hands only its result to cotmetrics. Below this line the code
    speaks cotmetrics' families ("26", "52", "CMR", "NPF").
    """
    return _FAMILY[canon_lookback(lookback)]


def family_label(family):
    """What to call a resolved family in text a reader sees: "52-week", "Custom". The
    cotmetrics family names ("CMR", "NPF") are column-name vocabulary, not copy."""
    if family in PUBLIC_LOOKBACKS:
        return f"{family}-week"
    for key, fam in _FAMILY.items():
        if fam == family:
            return _LOOKBACK_LABELS[key]
    return f"{LOOKBACK_DEFAULT}-week"


def column_label(column, family):
    """A cotmetrics column name as a reader should see it: the family token inside it
    ("Comm CMR Idx") becomes the control's word ("Comm Custom Idx"). Uniform windows
    and columns without the token pass through unchanged."""
    import re
    if family in PUBLIC_LOOKBACKS or family not in _FAMILY.values():
        return column
    word = family_label(family)
    return re.sub(rf"(?<![A-Za-z]){re.escape(family)}(?![A-Za-z])", word, column)


def lookback_weeks(family, asset):
    """A resolved lookback family (`resolve`'s result) as a number of weeks for one market.

    "26" and "52" name themselves; "CMR" and "NPF" are per instrument, from
    params.yaml (CmrLookbackWeeks and NpfLookbackWeeks).
    Resolved here because the control owns what its values mean, and the indexer's
    frames do not stamp it: `get_symbols_data` records the basis in `attrs` but not
    the window. Returns None for an unknown market, so a caller can draw nothing
    rather than guess.
    """
    from cotmetrics.indexer import get_indexer
    if family not in ("CMR", "NPF"):
        return int(family if family in PUBLIC_LOOKBACKS else LOOKBACK_DEFAULT)
    instrument = get_indexer().get_instrument_from_name(asset) if asset else None
    if instrument is None:
        return None
    if family == "CMR":
        return int(instrument.cmr_lookback)
    return int(instrument.npf_lookback)


def midweek_levels(asset, indexer=None):
    """The mid-week raw levels to draw on `asset`'s panels, or None.

    `CotIndexer.get_midweek_levels`: the Monday snapshots cotdata's weekly read
    drops, indexed by snapshot date. One frame feeds the three panels that plot a
    raw level: net positions in contracts, open interest, and net position as a
    percent of open interest. None when there are none (every market before the
    2026-12-16 release) so a caller passes it straight to `PlotCtx`.

    None on the Friday-reports view (`report_view`), which shows those reports only.

    None too on a cotmetrics without the method. The two repos deploy separately
    and a page that 500s on the older one has taken the site down before, so this
    extra degrades to "no marks" rather than gating the chart on the pair landing
    together.
    """
    if not asset or cadence.current_cadence() == cadence.WEEKLY:
        return None
    if indexer is None:
        from cotmetrics.indexer import get_indexer
        indexer = get_indexer()
    read = getattr(indexer, "get_midweek_levels", None)
    if read is None:
        return None
    frame = read(asset)
    return frame if frame is not None and not frame.empty else None


def superseded_levels(asset, indexer=None):
    """The reports `asset`'s rows replaced, for anything that must agree with its index.

    `CotIndexer.get_superseded_levels`: on the latest view the 0-100 indexes go on
    counting a Monday snapshot after Friday's report has taken its place as the week's
    row, so a band or a second index built here from the frame's rows alone would sit
    off them. This is that set, by report date, with the frame's net, OI-normalized and
    percent-of-OI columns. Hand a column of it to `indicators.every_report_range` or
    `every_report_range_index` (`superseded_series` picks the column).

    None means "score the rows alone", and passing it on does exactly that: the Friday
    view, a week with nothing replaced yet, and a cotmetrics without the method, for
    the reason `midweek_levels` gives. Not `midweek_levels`, although on a healthy
    latest view the two hold the same dates: that one answers what to DRAW, and still
    answers when the latest index could not be built and the weekly one is standing
    in, where the index counted no Monday at all.
    """
    if not asset:
        return None
    if indexer is None:
        from cotmetrics.indexer import get_indexer
        indexer = get_indexer()
    read = getattr(indexer, "get_superseded_levels", None)
    if read is None:
        return None
    frame = read(asset)
    return frame if frame is not None and not frame.empty else None


def superseded_series(asset, column, indexer=None):
    """One column of `superseded_levels`, or None when there is nothing to add."""
    frame = superseded_levels(asset, indexer=indexer)
    return frame[column] if frame is not None and column in frame.columns else None


def midweek_index(asset, lookback, basis, indexer=None):
    """The provisional mid-week index for `asset`'s index panel, or None.

    `CotIndexer.get_midweek_index`: each Monday snapshot that is not a row of the
    frame, on the same `lookback` family and `basis` as the frame the panel draws
    (pass the two exactly as they were passed to `get_symbols_data`, or the point
    and the line it hangs off are on different scales). On the latest view it is
    scored the way that view scores its rows, against every report in the lookback's
    calendar span (cotmetrics 0.25.0), so a replaced Monday reads back as the number
    the board showed while it was the newest row. For drawing, and for saying what
    changed since that report (`setup_changes`); never a setup of record.

    Usually None now: the latest view carries the newest snapshot as its own last row,
    and the Friday view shows no mid-week data. It still draws when the latest index
    could not be built and the weekly one is standing in for it.

    None when there is nothing to draw, and on a cotmetrics without the method,
    for the reason `midweek_levels` gives.
    """
    if not asset or cadence.current_cadence() == cadence.WEEKLY:
        return None
    if indexer is None:
        from cotmetrics.indexer import get_indexer
        indexer = get_indexer()
    read = getattr(indexer, "get_midweek_index", None)
    if read is None:
        return None
    frame = read(asset, lookback, basis)
    return frame if frame is not None and not frame.empty else None


def other_contracts_frame(asset, lookback, basis, indexer=None):
    """`(frame, label)` of the same equity market counted on the other contracts.

    An Equities market (the E-mini) gets its Combined reading; an Equities Combined
    market (cotmetrics.contracts) gets its E-mini one. Every other market returns
    (None, None), which is what makes the overlay a no-op there. `indexer` is the
    caller's: a page passes the one it already reads from, so a test that stubs the
    page's indexer stubs this read too.
    """
    import cotmetrics.contracts as contracts
    if indexer is None:
        from cotmetrics.indexer import get_indexer
        indexer = get_indexer()
    instrument = indexer.get_instrument_from_name(asset) if asset else None
    if instrument is None:
        return None, None
    if getattr(instrument, "twin_of", None) is not None:
        other = asset[:-len(contracts.COMBINED_SUFFIX)] if asset.endswith(
            contracts.COMBINED_SUFFIX) else None
        there = contracts.EMINI
    elif getattr(instrument, "emini_df", None) is not None:
        other, there = asset, contracts.COMBINED
    else:
        return None, None
    if other is None:
        return None, None
    frame = indexer.get_symbols_data(other, lookback, basis, contracts=there)
    if frame is None or frame.empty:
        return None, None
    return frame, CONTRACT_LABELS[there]


CONTRACT_LABELS = {"emini": "E-mini", "combined": "Combined"}


def register_lookback(control_id):
    """Two-way sync with `global_lookback_store`, so every page's Lookback is the
    same setting rather than nine settings that happen to share a name."""

    @callback(
        Output('global_lookback_store', 'data', allow_duplicate=True),
        Input(control_id, 'value'),
        State('global_lookback_store', 'data'),
        prevent_initial_call=True,
    )
    def to_global(value, current):
        new_val = canon_lookback(value)
        return no_update if new_val == current else new_val

    @callback(
        Output(control_id, 'value'),
        Input('global_lookback_store', 'data'),
        State(control_id, 'value'),
    )
    def from_global(value, current):
        new_val = canon_lookback(value)
        return no_update if new_val == current else new_val


# ── Model ─────────────────────────────────────────────────────────────────────

def model_options(choices):
    """Options with their tooltips, for the factory below AND for any callback
    that rewrites a model control's options later (the chart pages narrow them
    per plot). A callback that rebuilds options inline is how the tooltips
    disappeared at runtime on exactly the pages that narrow them."""
    return [{"label": vc.MODEL_LABELS[k], "value": k,
             "title": vc.MODEL_TOOLTIPS[k]} for k in choices]


def gate_model(model_key):
    """The model key this request may use. A public request always reads the default
    model (Raw PF, net contracts): the model choice is the NPF layer, and the
    OI-normalized basis behind the other choices is gated with it (phase 2 of
    docs/design/2026-11-21-public-lookbacks-npf-behind-login.md). Callers that also
    draw verdicts gate those separately, on `private_allowed`."""
    return model_key if private_allowed() else models.DEFAULT_MODEL.key


def private_style(style=None):
    """`style` for a control that only a signed-in request should see. For layouts:
    the component stays in the tree (its callbacks still wire up) but is not drawn."""
    style = dict(style or {})
    if not private_allowed():
        style["display"] = "none"
    return style


def model_select(control_id, choices=vc.MODEL_CHOICES, **overrides):
    """`choices` is the page's stance on MODEL_BOTH: verdict pages offer the real
    models, the chart pages add the overlay view. Tooltips ride on every option;
    they used to exist on three pages and not the other two."""
    return dbc.Select(**_merged(dict(
        id=control_id,
        persistence='session',
        options=model_options(choices),
        value=models.DEFAULT_MODEL.key,
        className="bg-dark text-white border-secondary",
    ), overrides))


def register_model(control_id, choices=vc.MODEL_CHOICES):
    """Two-way sync with `global_model_store`.

    The store can hold MODEL_BOTH (a chart page wrote it) while this control does
    not offer it. One reconciliation for that, everywhere: resolve to the model
    the overlay draws as its baseline (`vc.resolve_model_view`), which is also
    where a stale key lands, since `models.resolve` answers unknowns with the
    default. Strip and Crowd used to jump straight to the default instead of
    resolving; for every value that exists today the two rules agree, so this is
    a unification, not a change.
    """

    @callback(
        Output('global_model_store', 'data', allow_duplicate=True),
        Input(control_id, 'value'),
        State('global_model_store', 'data'),
        prevent_initial_call=True,
    )
    def to_global(value, current):
        new_val = value if value in choices else models.DEFAULT_MODEL.key
        return no_update if new_val == current else new_val

    @callback(
        Output(control_id, 'value'),
        Input('global_model_store', 'data'),
        State(control_id, 'value'),
    )
    def from_global(value, current):
        new_val = value if value in choices else vc.resolve_model_view(value)[0].key
        return no_update if new_val == current else new_val


# ── Target Date ───────────────────────────────────────────────────────────────

def target_date_dropdown(control_id, **overrides):
    # Imported here, not at module scope: the dates need the indexer, and
    # importing this module (tests, tooling) must not.
    from cotmetrics.indexer import get_indexer
    dates = get_indexer().get_available_dates()
    return dcc.Dropdown(**_merged(dict(
        id=control_id,
        options=[{'label': d, 'value': d} for d in dates],
        value=dates[0] if dates else None,
        className="dash-dropdown bg-dark text-white",
        searchable=True,
        clearable=False,
        style={'borderRadius': '8px'},
    ), overrides))


def week_for_store(value, dates):
    """What a selection is WORTH REMEMBERING as, for `global_week_store`.

    None means "tracking the newest week": picking the current newest is the
    default nobody chose, and storing its concrete date would pin every page to
    it the moment a release made it old. Only a deliberately chosen OLDER week
    is stored as itself. This is `next_date_selection`'s was-on-newest test,
    moved from per-control arithmetic into the stored value, which is what lets
    five pages share one answer.
    """
    if not dates or not value or value == dates[0] or value not in dates:
        return None
    return value


def resolve_week(stored, dates):
    """The week a Target Date control should show for a stored value.

    None (tracking) and a stale date (a week list this session has never seen,
    which full history makes near-impossible but a cleared store does not) both
    land on the newest week, because "the newest" is the only answer that is
    never a lie.
    """
    if not dates:
        return None
    if stored and stored in dates:
        return stored
    return dates[0]


def register_target_date(control_id):
    """Sync with `global_week_store`, and re-offer the weeks on a release.

    One as-of week for the whole visit: park the Heatmap on an old week and the
    Strip shows the same week on arrival, exactly as model and lookback already
    travel. A tab sitting on the newest week follows a Friday release (the store
    holds None, which resolves to whatever is newest NOW); one parked on an
    older week stays put with the new week offered in the dropdown. That split
    used to live in `next_date_selection` per control and could not be shared;
    encoding it in the stored value is what makes it global. Every page with a
    Target Date gets all of this by construction; Positioning shipped without
    even the release-follow and stranded open tabs on release day.
    """
    from cotmetrics.indexer import get_indexer

    @callback(
        Output(control_id, 'options'),
        Output(control_id, 'value'),
        Input('cot_release_store', 'data'),
        Input('global_week_store', 'data'),
        State(control_id, 'options'),
        State(control_id, 'value'),
    )
    def follow(_release, stored, current_options, current_value):
        dates = get_indexer().get_available_dates()
        if not dates:
            return no_update, no_update
        options = [{'label': d, 'value': d} for d in dates]
        value = resolve_week(stored, dates)
        # no_update on the quiet paths, or the five-minute release tick would
        # re-render the control and re-fire the page's grid callback for every
        # open tab that changed nothing.
        return (no_update if options == current_options else options,
                no_update if value == current_value else value)

    @callback(
        Output('global_week_store', 'data', allow_duplicate=True),
        Input(control_id, 'value'),
        State('global_week_store', 'data'),
        prevent_initial_call=True,
    )
    def to_global(value, stored):
        if not value:
            return no_update
        new_val = week_for_store(value, get_indexer().get_available_dates())
        return no_update if new_val == stored else new_val


# ── URL deep links ────────────────────────────────────────────────────────────
#
# The read half lives here as pure parsers plus one register function; the write
# half (reflecting the stores back into the address bar) is a clientside callback
# in app_cot, because the address bar is app chrome, not a control.

def deep_link_params(search, dates=()):
    """Validated global-store writes from a URL query string.

    Only params that are PRESENT and VALID appear in the result, and absence
    means "leave the store alone". That is what makes it safe to feed every
    `url.search` change through this: navbar navigation produces URLs with no
    query at all, and a link that resets a session's parked week or chosen
    model just for being clicked would make navigation destructive.

    `date` is checked against the real week list and normalized through
    `week_for_store`, so a link to the newest week stores "tracking" rather
    than pinning the session to a date about to go stale, and a link to a week
    that does not exist is dropped rather than stored as a claim the pages
    would silently round to the newest while the URL kept asserting it.
    """
    if not search:
        return {}
    parsed = urllib.parse.parse_qs(search.lstrip('?'))

    out = {}
    date = parsed.get('date', [None])[0]
    if date and date in dates:
        out['global_week_store'] = week_for_store(date, dates)
    model = parsed.get('model', [None])[0]
    if model in vc.MODEL_VIEW_CHOICES and gate_model(model) == model:
        out['global_model_store'] = model
    lookback = parsed.get('lookback', [None])[0]
    if lookback in LOOKBACK_CHOICES and canon_lookback(lookback) == lookback:
        # Only a value this request may use. Every reader re-canonicalises anyway, so
        # a gated value could never become a window; storing it would still leave it
        # in the address bar on pages with no lookback control to reset it.
        out['global_lookback_store'] = lookback
    return out


def asset_from_search(search):
    """The ?asset= name in a URL query, or None."""
    if not search:
        return None
    return urllib.parse.parse_qs(search.lstrip('?')).get('asset', [None])[0]


def forced_asset(search):
    """(asset_class, asset) for a ?asset= link naming a real market, else None.

    The class rides along because a deep link must be self-sufficient: the
    session's persisted class is whatever the reader last browsed, and honouring
    it would put the linked market's name into a selector whose list does not
    contain it.
    """
    from cotmetrics.indexer import get_indexer
    name = asset_from_search(search)
    if not name:
        return None
    instrument = get_indexer().get_instrument_from_name(name)
    if not instrument:
        return None
    return instrument.asset_class, name


def forced_assets(search):
    """(asset_classes, names) for an ?assets= link naming real markets, else None.

    The multi-market sibling of `forced_asset`: comma-separated names, unknown
    ones dropped rather than failing the link (a market renamed after the link
    was copied should not blank the board), and the classes ride along for the
    same self-sufficiency reason. None only when nothing in the list is real.
    """
    from cotmetrics.indexer import get_indexer
    if not search:
        return None
    raw = urllib.parse.parse_qs(search.lstrip('?')).get('assets', [None])[0]
    if not raw:
        return None
    classes, names = [], []
    for name in raw.split(','):
        name = name.strip()
        instrument = get_indexer().get_instrument_from_name(name) if name else None
        if instrument:
            names.append(name)
            if instrument.asset_class not in classes:
                classes.append(instrument.asset_class)
    if not names:
        return None
    return classes, names


def register_asset_link(control_id):
    """Keep ?asset= in the address bar agreeing with a single-asset page's control.

    replaceState, not pushState: the asset is view state, and a history entry
    per selection would turn the back button into an undo stack. Merging
    through URLSearchParams preserves whatever else the query carries (the
    global date/model/lookback params written by app_cot's sync). Navigation
    clears it naturally: the router pushes a bare pathname, so the next page
    does not inherit an asset it never asked for.

    The getElementById guard is load-bearing, not defensive. Navigating away
    fires the old page's asset-options callback too (its url.search input just
    changed), and that callback's output pokes this control while the router is
    swapping pages; without the guard the mirror then ran against the NEW
    page's location and stamped the old page's asset onto it (observed:
    /strip?asset=Copper after leaving /analysis). A control no longer in the
    document has no page to describe, so it writes nothing.
    """
    clientside_callback(
        f"""
        function(asset) {{
            if (!document.getElementById('{control_id}')) {{
                return window.dash_clientside.no_update;
            }}
            const params = new URLSearchParams(window.location.search);
            if (asset) {{ params.set('asset', asset); }} else {{ params.delete('asset'); }}
            const q = params.toString();
            const next = window.location.pathname + (q ? '?' + q : '');
            if (next !== window.location.pathname + window.location.search) {{
                history.replaceState(null, '', next);
            }}
            return window.dash_clientside.no_update;
        }}
        """,
        Output('url_sync_sink', 'data', allow_duplicate=True),
        Input(control_id, 'value'),
        prevent_initial_call=True,
    )
