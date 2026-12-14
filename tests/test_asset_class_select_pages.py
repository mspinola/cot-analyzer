"""The asset-class control on the pages that show one class at a time: a select.

OI Alignment and Aggregation carried the same inline radio row the Analysis stack
did (that page's own tests are in test_analysis_views). layout() reads the class
list, so the indexer is stubbed: this suite runs without a populated COTDATA_STORE.
"""
import dash
import dash_bootstrap_components as dbc

# `dash.register_page` runs at import of the page module and refuses to run
# without an app. The page's own logic is what is under test, not the routing.
dash.Dash(__name__, use_pages=True, pages_folder='')

import pages.analytics.aggregation as aggregation  # noqa: E402
import pages.analytics.oi_alignment as oi_alignment  # noqa: E402


class _StubIndexer:
    def get_asset_classes(self, include_combined=False):
        return ["Equities", "Grains", "Metals"]

    def get_default_asset_class(self):
        return "Equities"

    def get_assets_for_asset_class(self, asset_class):
        return {"Equities": ["DOW", "Russell"], "Grains": ["Corn", "Wheat"]}[asset_class]


def _find(node, wanted):
    if isinstance(node, (list, tuple)):
        for child in node:
            hit = _find(child, wanted)
            if hit is not None:
                return hit
        return None
    if node is None or isinstance(node, str):
        return None
    if getattr(node, "id", None) == wanted:
        return node
    return _find(getattr(node, "children", None), wanted)


def test_oi_alignments_asset_class_is_a_single_choice_select(monkeypatch):
    """The same control as the Analysis stack's, replacing the same radio row.
    Same id, `value` and `options`, so update_oi_alignment_asset_options is
    untouched."""
    monkeypatch.setattr(oi_alignment, "get_indexer", lambda: _StubIndexer())
    control = _find(oi_alignment.layout(), "oi_alignment_asset_class_selector")
    assert isinstance(control, dbc.Select)
    assert [o["value"] for o in control.options] == ["Equities", "Grains", "Metals"]
    assert control.value == "Equities"
    assert control.style["width"].endswith("px")
    assert "control-mobile-full" in control.className


def test_oi_alignments_class_is_still_not_remembered_between_visits(monkeypatch):
    """The radio row carried no persistence, so the page opened on the default
    class (or the one a ?asset= link names) every time. The swap keeps that."""
    monkeypatch.setattr(oi_alignment, "get_indexer", lambda: _StubIndexer())
    control = _find(oi_alignment.layout(), "oi_alignment_asset_class_selector")
    assert not control.persistence


def test_oi_alignments_class_select_still_drives_the_asset_list(monkeypatch):
    monkeypatch.setattr(oi_alignment, "get_indexer", lambda: _StubIndexer())
    ctx = type("Ctx", (), {"triggered": [
        {"prop_id": "oi_alignment_asset_class_selector.value"}]})()
    monkeypatch.setattr(oi_alignment.dash, "callback_context", ctx)
    _, options, asset = oi_alignment.update_oi_alignment_asset_options("", "Grains", "DOW")
    assert [o["value"] for o in options] == ["Corn", "Wheat"]
    assert asset == "Corn"


def test_aggregations_class_is_a_single_choice_select(monkeypatch):
    monkeypatch.setattr(aggregation, "get_indexer", lambda: _StubIndexer())
    control = _find(aggregation.layout(), "agg_asset_class_selector")
    assert isinstance(control, dbc.Select)
    assert [o["value"] for o in control.options] == ["Equities", "Grains", "Metals"]
    assert control.value == "Equities"
    # This page did remember its class for the session, and still does.
    assert control.persistence == "session"
    assert control.style["width"].endswith("px")
    assert "control-mobile-full" in control.className


def test_aggregations_class_select_still_drives_the_asset_list(monkeypatch):
    """A class in, that class's markets out, and markets of another class dropped:
    the page aggregates within one class only."""
    monkeypatch.setattr(aggregation, "get_indexer", lambda: _StubIndexer())
    options, value = aggregation.update_agg_asset_options("Grains", ["DOW", "Wheat"])
    assert [o["value"] for o in options] == ["Corn", "Wheat"]
    assert value == ["Wheat"]
