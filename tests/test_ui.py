"""Smoke test: the whole window builds, every page shows, modes and the demo run work."""
import time


def pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_window_smoke(home, qapp):
    from fisch_macro.ui import theme
    theme.load_fonts()
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.main_window import SECTIONS, MainWindow

    ctx = AppContext()
    assert not ctx.controller.engine.demo        # real fishing is the default
    ctx.set("general.engine", "demo")
    assert ctx.controller.engine.demo
    w = MainWindow(ctx)
    w.start()
    assert len(SECTIONS) <= 9                     # a short sidebar; pages sit as tabs inside
    for i, section in enumerate(w.full.sections):
        for tab in range(len(section.tab_names())):
            w.full.show_page(i, tab)
            pump(qapp, 0.02)
    w.full.open_tab("fishing", "Detection")
    assert w.full.pages.currentIndex() == 1 and w.full.sections[1].current_tab() == 3
    ctx.controller.engine.speed = 200
    ctx.controller.start()
    pump(qapp, 1.0)
    assert w.stack.currentIndex() == 1          # compact corner on start
    ctx.controller.stop()
    assert w.stack.currentIndex() == 0
    assert len(ctx.history.sessions()) <= 1
    for mode in ("fullscreen", "compact", "windowed"):
        w.set_mode(mode)
        pump(qapp, 0.05)
        assert ctx.get("window.mode") == mode
    w.full.open_tab("general", "Look")
    ctx.set("appearance.accent_color", "#FF7AD9")
    assert ctx.palette.seafoam == "#FF7AD9"
    ctx.set("appearance.glass_style", "frosted")
    ctx.set("appearance.glass_blur", 10)
    ctx.set("appearance.background_dim", 30)
    pump(qapp, 0.05)
    ctx.set("appearance.accent_color", "")
    pump(qapp, 0.05)
    ctx.set("rod.name", "Rapid Rod")
    assert ctx.get("casting.max_wait_s") == 5 * round(60 * 0.11 / 5) or ctx.get("casting.max_wait_s") == 10
    ctx.set("rod.name", "Steady Rod")
    assert ctx.get("shake.click_delay_ms") == 20
    ctx.set("rod.enchant", "Hasty")
    assert ctx.get("casting.max_wait_s") == 65  # Steady -60 lure + Hasty +55 = -5 -> 60*1.05 rounded
    w.close()



def test_freeze_screen_tool(home, qapp):
    import fakegame as fg
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.snapshot import SnapshotTool, sample_color

    img = fg.reel(fg.scene(), 851, 960)
    fg.shake_button(img, 300, 200)
    assert sample_color(img, 300, 150) == "#3E445A"
    ctx = AppContext()
    tool = SnapshotTool(ctx, img, (0, 0))
    tool.show()
    pump(qapp, 0.1)
    tool._set_mode("detection.shake_button_color")
    tool.close()
    pump(qapp, 0.1)


def test_scan_reel_bar_from_freeze_screen(home, qapp):
    import fakegame as fg
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.snapshot import SnapshotTool

    img = fg.styled_reel(fg.scene(), "two_tone")
    ctx = AppContext()
    tool = SnapshotTool(ctx, img, (0, 0))
    tool._set_mode("scan_bar")
    tool._scan_bar(760, 925)
    st = ctx.current_tuning()
    assert st is not None and len(st.bar_colors) == 2 and abs(st.bar_frac - 260 / 778) < 0.02
    tool.close()


def test_old_profiles_move_to_the_smart_controller_once(home, qapp):
    from fisch_macro.ui.context import AppContext

    ctx = AppContext()
    ctx.set("reel.controller", "pd")
    (home / "migrations.json").unlink()
    ctx2 = AppContext()
    assert ctx2.get("reel.controller") == "smart"
    ctx2.set("reel.controller", "pd")            # picked by hand afterwards: stays
    assert AppContext().get("reel.controller") == "pd"


def test_debug_screenshots_turn_on_at_60_fps_in_every_profile_once(home, qapp):
    from fisch_macro.ui.context import AppContext

    ctx = AppContext()
    assert ctx.get("detection.debug_screenshots") is True and ctx.get("detection.fps") == 60
    ctx.store.new_profile("Second")
    for name in ("Default", "Second"):
        ctx.store.set_active_profile(name)
        ctx.set("detection.debug_screenshots", False)
        ctx.set("detection.fps", 120)
    (home / "migrations.json").unlink()            # settings saved by an older version
    ctx2 = AppContext()
    for name in ("Default", "Second"):
        values = ctx2.store.profile_values(name)["detection"]
        assert values["debug_screenshots"] is True and values["fps"] == 60
    ctx2.set("detection.debug_screenshots", False)  # switched off by hand afterwards: stays off
    assert AppContext().get("detection.debug_screenshots") is False


def test_debug_screenshots_are_written_off_the_fishing_thread(home):
    import numpy as np
    from fisch_macro import paths
    from fisch_macro.core import live_engine

    writer = live_engine._shot_writer()
    img = np.zeros((40, 60, 3), np.uint8)
    assert writer.put("20261219-120000-reel-start.png", img)
    img[:] = 255                                   # the frame can be reused right away
    writer.join()
    saved = paths.debug_dir() / "20261219-120000-reel-start.png"
    assert saved.exists()
    import cv2
    assert cv2.imread(str(saved)).max() == 0


def test_sovereign_enchant_shows_the_affix_pickers(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.fishing import RodPage

    ctx = AppContext()
    page = RodPage(ctx)
    rows = page._rod_rows
    assert not rows["rod.secondary_enchant"].isHidden() and rows["rod.affix_twisted"].isHidden()
    ctx.set("rod.name", "Steady Rod")
    ctx.set("rod.enchant", "Steady Crown")
    assert rows["rod.secondary_enchant"].isHidden()
    for pillar in ("twisted", "quest", "limited"):
        assert not rows[f"rod.affix_{pillar}"].isHidden()
    combo = rows["rod.affix_twisted"].combo
    assert {combo.itemData(i) for i in range(combo.count())} == {"", "Twisted", "Crested (affix)"}
    ctx.set("rod.affix_limited", "Spooky (affix)")
    assert ctx.rod_combo().control == round(0.1 + 0.1 + 0.05, 3)
    assert ctx.get("reel.dead_zone_px") == round(8 * (0.3 + 0.25) / 0.3)   # auto-tuned from the bar
    ctx.set("rod.enchant", "Hasty")
    assert not rows["rod.secondary_enchant"].isHidden() and rows["rod.affix_limited"].isHidden()
    ctx.set("rod.enchant", "Northstar")               # fills both slots, and takes no affixes
    assert rows["rod.secondary_enchant"].isHidden() and rows["rod.affix_limited"].isHidden()
    page.deleteLater()


def test_about_page_lists_every_file_location(home, qapp):
    from fisch_macro import paths
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.info import AboutPage

    ctx = AppContext()
    page = AboutPage(ctx)
    page.files.refresh()
    names = [n for n, _p, _w in paths.locations()]
    assert {"Settings file", "Catch history", "Logs", "Debug screenshots", "Update downloads"} <= set(names)
    for _name, path, _what in paths.locations()[1:]:
        assert path == home or home in path.parents      # all user data sits in the data folder
    assert "data uses" in page.files.total.text()
    assert paths.uninstaller() is None                   # running from source
    page.deleteLater()


def test_pages_are_built_when_first_opened(home, qapp):
    """Only Home is made at launch (building every page up front made the app slow to open)."""
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.main_window import MainWindow

    ctx = AppContext()
    w = MainWindow(ctx)
    built = [(s.title, i) for s in w.full.sections for i, p in enumerate(s.pages) if p is not None]
    assert built == [("Home", 0)]
    fishing = w.full.sections[1]
    w.full.sidebar.buttons[1].click()                    # the sidebar opens the section's first tab
    assert [p is not None for p in fishing.pages] == [True] + [False] * 5
    fishing.tab_buttons[3].click()
    detection = fishing.pages[3]
    assert detection is not None and fishing.stack.currentWidget() is detection
    assert fishing.stack.count() == len(fishing.pages)   # the blank is gone, so the tabs keep their places
    w.full.open_tab("fishing", "Rod")
    w.full.open_tab("fishing", "Detection")
    assert fishing.pages[3] is detection                 # kept, not built again
    ctx.set("general.show_advanced", not ctx.get("general.show_advanced"))
    w.full.open_tab("fishing", "Cast, shake & reel")
    assert fishing.pages[1].view_toggle.isChecked() == ctx.get("general.show_advanced")
    w.close()


def test_discord_tab_shows_a_send_problem_from_before_it_was_opened(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.discord import discord_page

    ctx = AppContext()
    ctx.alerts.discord_result.emit(False, "Not sent to Discord: no webhook is saved.")
    page = discord_page(ctx)
    assert "no webhook" in page.sent_label.text()
    page.deleteLater()


def test_top_bar_profile_list_makes_and_manages_profiles(home, qapp, monkeypatch):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.main_window import MainWindow
    from fisch_macro.ui.pages import profiles

    ctx = AppContext()
    w = MainWindow(ctx)
    combo = w.full.top.profile
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert w.full.top.NEW_PROFILE in texts and w.full.top.MANAGE_PROFILES in texts
    asked = []
    monkeypatch.setattr(profiles, "new_profile", lambda c, parent: asked.append(c))
    w.full.top._profile_picked(combo.findData("__new__"), w)
    assert asked == [ctx] and combo.currentData() == ctx.store.active_profile
    w.full.top._profile_picked(combo.findData("__manage__"), w)
    section = w.full.sections[w.full.pages.currentIndex()]
    assert section.tab_names()[section.current_tab()] == "Profiles"
    w.close()


def test_never_opens_in_compact_corner(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.main_window import MainWindow

    ctx = AppContext()
    ctx.set("general.engine", "demo")
    w = MainWindow(ctx)
    w.start()
    w.set_mode("fullscreen")
    pump(qapp, 0.05)
    w.set_mode("compact")               # closed while in the compact corner
    pump(qapp, 0.05)
    w.close()

    ctx = AppContext()
    assert ctx.get("window.mode") == "compact"
    w = MainWindow(ctx)
    w.start()
    pump(qapp, 0.05)
    assert w.stack.currentIndex() == 0          # full dashboard, not the corner panel
    assert w._mode == "fullscreen"              # the last big mode used
    assert ctx.get("window.mode") == "fullscreen"
    w.set_mode("windowed")
    w.resize(380, 420)                          # can't squash the dashboard until text clips
    pump(qapp, 0.05)
    assert w.width() >= 900 and w.height() >= 560
    w.close()

    ctx = AppContext()                          # no big mode remembered yet -> windowed
    ctx.set("window.mode", "compact")
    w = MainWindow(ctx)
    w._state.pop("last_big_mode", None)
    w.start()
    assert w._mode == "windowed"
    w.close()
