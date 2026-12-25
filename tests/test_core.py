import time

from fisch_macro.core import hotkeys, rods
from fisch_macro.core.history import History
from fisch_macro.core.stats import CatchRecord, SessionStats


def test_rod_data_loads_and_is_unique():
    names = [r.name for r in rods.rods()]
    assert len(names) > 250
    assert len(names) == len(set(names))
    assert rods.find_rod("Steady Rod").big_shake_button
    assert rods.enchants("secondary") and rods.enchants("primary")


def test_combine_adds_enchant_stats():
    c = rods.combine("Rapid Rod", "Hasty", "Overclocked")
    assert c.lure_speed == 89 + 55
    assert c.progress_speed == 0          # Overclocked is Forced Progress Speed, not counted
    s = rods.combine("Steady Rod", "Controlled")
    assert abs(s.control - 0.25) < 1e-9 and rods.bar_fraction(s.control) == 0.55


def test_suggestions_follow_stats():
    fast = rods.suggest(rods.combine("Rapid Rod", "Hasty")).values
    slow = rods.suggest(rods.combine("Steady Rod")).values
    assert fast["casting.max_wait_s"] < slow["casting.max_wait_s"]
    assert fast["casting.max_wait_s"] == 10      # lure capped at 99%
    assert slow["shake.click_delay_ms"] == 20    # Steady Rod: bigger shake button
    inf = rods.suggest(rods.combine("Silly Fun Happy Rod")).values   # infinite lure and resilience
    assert inf["casting.max_wait_s"] == 10
    calm = rods.suggest(rods.combine("Abyssal Specter Rod")).values
    wild = rods.suggest(rods.combine("Midas Rod")).values
    assert calm["reel.sensitivity"] < wild["reel.sensitivity"]
    assert wild["reel.controller"] == "smart" and wild["reel.prediction"] > calm["reel.prediction"]
    from fisch_macro.settings import schema
    for path, value in {**fast, **slow, **calm, **wild, **inf}.items():
        assert schema.setting(path).coerce(value) == value, path


def test_stats():
    st = SessionStats()
    now = time.time()
    for ok in (True, True, False, True):
        st.record(CatchRecord(now, ok, reel_s=5))
    assert st.caught == 3 and st.failed == 1
    assert st.streak == 1 and st.best_streak == 2
    assert st.buckets(10, 3, now) == [0, 0, 3]


def test_history(tmp_path):
    h = History(tmp_path / "h.db")
    st = SessionStats(profile="P")
    st.record(CatchRecord(time.time(), True, 4))
    h.add(st, "stopped by you", demo=True)
    rows = h.sessions()
    assert len(rows) == 1 and rows[0].demo
    assert h.sessions(include_demo=False) == []
    h.export_csv(rows, tmp_path / "out.csv")
    assert "stopped by you" in (tmp_path / "out.csv").read_text(encoding="utf-8")


def test_hotkey_parse():
    assert hotkeys.parse("F6") == (0, 0x75)
    assert hotkeys.parse("Ctrl+Shift+K") == (hotkeys.MOD_CONTROL | hotkeys.MOD_SHIFT, ord("K"))


def test_screen_scaling():
    from fisch_macro.core import screen
    vals = {"detection.resolution": "1920x1080", "detection.custom_width": 1920,
            "detection.custom_height": 1080, "detection.display_scale": "100",
            "detection.region": [0, 0, 0, 0]}
    get = vals.__getitem__
    assert screen.screen_size(get) == (1920, 1080)
    assert screen.capture_region(get) == list(screen.DEFAULT_REGION)
    vals["detection.resolution"] = "2560x1440"
    assert screen.scale_point(960, 540, screen.screen_size(get)) == (1280, 720)
    assert screen.capture_region(get) == [0, 0, 2560, 1440]
    vals["detection.resolution"] = "custom"
    vals["detection.custom_width"], vals["detection.custom_height"] = 3840, 2160
    assert screen.scale_region([10, 20, 30, 40], screen.screen_size(get)) == [20, 40, 60, 80]
    vals["detection.region"] = [1, 2, 3, 4]
    assert screen.capture_region(get) == [1, 2, 3, 4]
    vals["detection.display_scale"] = "125"
    assert screen.display_scale(get) == 1.25


def test_event_enchant_slots_and_infusion():
    from fisch_macro.core import rods
    secondary = {e.name for e in rods.enchants("secondary")}
    primary = {e.name for e in rods.enchants("primary")}
    assert {"Peppermint", "Ribboned"} <= secondary and not {"Northstar", "Eldritch"} & secondary
    assert "Peppermint" not in primary and {"Holiday", "Northstar", "Eldritch", "Merry"} <= primary
    plain = rods.combine("Steady Rod", "", "Peppermint")
    infused = rods.combine("Steady Rod", "", "Peppermint", 20)
    base = rods.find_rod("Steady Rod")
    assert infused.luck == round(base.luck * 1.2 + 25, 2)
    assert infused.control == round(base.control * 1.2, 3)
    assert plain.luck == base.luck + 25
    assert rods.combine("Steady Rod", infusion=99).infusion == rods.INFUSION_MAX
    assert any("infusion" in n for n in infused.notes)
