"""What the navbar menus carry, and which entries the Dash router must not claim.

The menus are built from the tuples in `app_cot`, so a label or a path is cheap to
change and nothing here guards that. The expensive bit is the wiring: a dropdown entry
pointing off-origin needs `external_link=True`, or dbc hands the click to the
client-side router, which cannot leave the origin and answers with the SPA's own 404
for a site that is up. It fails silently in the one place nobody runs locally, so it is
pinned here.
"""
import app_cot
import routing


def _items(menu_label):
    """The DropdownMenuItem children of the navbar menu with this label."""
    menus = [c for c in app_cot.navbar.children[2].children.children
             if getattr(c, 'label', None) == menu_label]
    assert len(menus) == 1, f"expected one {menu_label!r} menu, found {len(menus)}"
    return menus[0].children


def _groups():
    """Monitors as {sub-menu name: [its link items]}, in menu order."""
    return {g.children[0].children: g.children[1].children for g in _items("Monitors")}


def _monitor_links():
    return [i for links in _groups().values() for i in links]


def test_the_monitors_menu_groups_the_tape_the_trend_books_and_the_other_funds():
    assert {name: [(i.children, i.href) for i in links] for name, links in _groups().items()} == {
        "Market": [
            ("Market Internals", "https://internals.bluemagicai.com/"),
            ("ETF Positioning", "https://etf.bluemagicai.com/"),
            ("Investor Sentiment", "https://sentiment.bluemagicai.com/")],
        "Consensus": [
            ("Consensus Snapshot", "https://consensus.bluemagicai.com/")],
        "Trend Followers": [
            ("Trend Following Summary", "https://trend.bluemagicai.com/"),
            ("DBMF Positioning", "https://dbmf.bluemagicai.com/"),
            ("AHLT Trend Book", "https://ahlt.bluemagicai.com/"),
            ("KMLM Trend Index", "https://kmlm.bluemagicai.com/")],
        "Other Funds": [
            ("ORR Book", "https://orr.bluemagicai.com/"),
            ("ALLW All Weather", "https://allw.bluemagicai.com/"),
            ("Roundhill Fund Books", "https://roundhill.bluemagicai.com/")],
    }
    assert list(_groups()) == ["Market", "Consensus", "Trend Followers", "Other Funds"]


def test_a_sub_menu_name_is_not_a_link_and_does_not_close_the_menu():
    """Without toggle=False a tap on the name, the only way to open it on a tablet,
    shuts the whole menu."""
    for group in _items("Monitors"):
        name = group.children[0]
        assert name.toggle is False and getattr(name, "href", None) is None


def test_the_menu_lists_the_trend_funds_the_header_row_folds_into_one_entry():
    from components import sentiment_static
    hrefs = [i.href for i in _monitor_links()]
    for _, url in (sentiment_static.TREND_GROUP, *sentiment_static.TREND, *sentiment_static.SITES):
        assert url in hrefs


def test_an_off_origin_entry_leaves_the_dash_router_alone():
    """Without external_link the click never reaches dbmf.bluemagicai.com: the SPA
    resolves the href itself and renders its page-not-found instead."""
    for item in _monitor_links():
        off_origin = item.href.startswith("http")
        assert item.external_link is off_origin
        assert (item.target == "_blank") is off_origin


def test_market_internals_is_linked_once_and_only_at_its_own_site():
    """It left the app for internals.bluemagicai.com; an in-app entry would be a
    link to a redirect."""
    hrefs = [i.href for i in _items("Analytics") + _monitor_links()]
    assert "/internals" not in hrefs
    assert hrefs.count(routing.INTERNALS_URL) == 1


def test_the_old_internals_address_redirects_to_the_site():
    """Bookmarks and the links older monitor pages carry must keep working, and the
    unknown-path guard must admit the path or the route never runs."""
    assert "/internals" in routing.EXTRA_PATHS
    response = app_cot.app.server.test_client().get("/internals")
    assert response.status_code == 301
    assert response.headers["Location"] == "https://internals.bluemagicai.com/"


def test_the_views_menu_holds_the_boards_and_they_left_the_top_row():
    assert [(i.children, i.href) for i in _items("Views")] == [
        ("Scorecard", "/scorecard"), ("Heatmap", "/heatmap"), ("Strip", "/strip")]
    top = [getattr(c.children, 'href', None) for c in app_cot.navbar.children[2].children.children
           if not hasattr(c, 'label')]
    assert not {"/heatmap", "/strip", "/scorecard"} & set(top)


def test_the_short_consensus_address_redirects_to_the_site():
    assert "/consensus" in routing.EXTRA_PATHS
    response = app_cot.app.server.test_client().get("/consensus")
    assert response.status_code == 301
    assert response.headers["Location"] == "https://consensus.bluemagicai.com/"


def test_the_new_consensus_monitor_wears_the_new_chip_in_the_menu():
    """The chip the monitors row draws (sentiment_static.NEW_UNTIL), here as a class
    custom.css turns into the same "New" label: on the entry and on its group's name,
    which is all a reader sees before hovering. Nothing else wears it."""
    from components import sentiment_static
    if not sentiment_static.is_new("Consensus"):
        return
    marked = [i.children for i in _monitor_links() if "nav-new-after" in (i.className or "")]
    assert marked == ["Consensus Snapshot"]
    labels = {g.children[0].children: g.children[0].className for g in _items("Monitors")}
    assert "nav-new-after" in labels["Consensus"]
    assert all("nav-new-after" not in c for name, c in labels.items() if name != "Consensus")


def test_consensus_has_its_own_link_in_the_top_row_with_the_same_chip():
    """Off-origin, so it needs external_link for the same reason the menu entries do."""
    from components import sentiment_static
    links = [c.children for c in app_cot.navbar.children[2].children.children
             if getattr(c.children, "href", None) == routing.CONSENSUS_URL]
    assert [link.children for link in links] == ["Consensus"]
    assert links[0].external_link is True and links[0].target == "_blank"
    chip = "nav-new-after" in (links[0].className or "")
    assert chip is sentiment_static.is_new("Consensus")
