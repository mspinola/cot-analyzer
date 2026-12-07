"""The asset class control on the Setups page scopes the setups strip and hides the
screener sections left out, without narrowing the board sweep."""
import dash

dash.Dash(__name__, use_pages=True, pages_folder="")

import pages.setups as setups  # noqa: E402

ROWS = [{"asset": "Gold", "asset_class": "Metals"},
        {"asset": "Coffee", "asset_class": "Softs"},
        {"asset": "Euro FX", "asset_class": "Currencies"}]
IDS = [{"type": "accordion-item", "index": c} for c in ("Metals", "Softs", "Currencies")]


def test_rows_keep_only_the_selected_classes():
    kept = setups.rows_in_classes(ROWS, ["Softs", "Currencies"])
    assert [r["asset"] for r in kept] == ["Coffee", "Euro FX"]


def test_an_unrendered_checklist_means_every_class():
    assert setups.rows_in_classes(ROWS, None) == ROWS


def test_an_empty_selection_shows_no_setups():
    assert setups.rows_in_classes(ROWS, []) == []


def test_sections_left_out_are_hidden_not_removed():
    styles = setups.show_selected_sections(["Metals"], IDS)
    assert len(styles) == len(IDS)
    assert [s.get("display") for s in styles] == [None, "none", "none"]


def test_every_section_shows_before_the_checklist_renders():
    assert all("display" not in s for s in setups.show_selected_sections(None, IDS))
