"""Basic and Advanced settings views."""
from fisch_macro.settings import schema


def test_every_page_keeps_key_settings_in_basic_view():
    basic = {s.path for s in schema.all_settings() if s.basic}
    for must in ("general.engine", "general.show_advanced", "rod.name", "detection.resolution",
                 "safety.stop_after_minutes", "hotkeys.start_stop"):
        assert must in basic
    assert len(basic) < len(schema.all_settings()) / 2          # the Basic view is short


def test_settings_hide_and_show_with_the_switch(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.fishing import FishingPage
    from fisch_macro.ui.pages.info import general_page
    ctx = AppContext()
    page = general_page(ctx)
    rows = page.block.rows
    assert not ctx.get("general.show_advanced")
    assert not rows["general.log_level"].isVisibleTo(page) and rows["general.engine"].isVisibleTo(page)
    assert page.block.hidden_note.isVisibleTo(page)
    page.view_toggle.setChecked(True)
    assert ctx.get("general.show_advanced")
    assert rows["general.log_level"].isVisibleTo(page) and not page.block.hidden_note.isVisibleTo(page)
    fishing = FishingPage(ctx)                      # follows the same switch
    assert fishing.view_toggle.isChecked()
    ctx.set("general.show_advanced", False)
    assert not page.view_toggle.isChecked() and not rows["general.log_level"].isVisibleTo(page)
