"""The Start check: Roblox's settings file is read safely, and real fishing doesn't start while
something it needs is missing."""
from fisch_macro.core import health, robloxcfg
from fisch_macro.core.engine import DemoEngine, FishingEngine, SessionController

SAMPLE = """<roblox version="4">
\t<Item class="UserGameSettings" referent="RBX0">
\t\t<Properties>
\t\t\t<bool name="Fullscreen">true</bool>
\t\t\t<int name="GraphicsQualityLevel">21</int>
\t\t\t<token name="PreferredTextSize">1</token>
\t\t\t<bool name="UiNavigationKeyBindEnabled">false</bool>
\t\t</Properties>
\t</Item>
</roblox>"""


def _get(over=None):
    vals = {"shake.mode": "click"}
    vals.update(over or {})
    return vals.get


def test_settings_file_is_read_by_pattern(tmp_path):
    values = robloxcfg.parse(SAMPLE)
    assert values["Fullscreen"] == "true" and values["GraphicsQualityLevel"] == "21"
    assert robloxcfg.flag(values, robloxcfg.UI_NAVIGATION) is False
    assert robloxcfg.flag(values, "Missing") is None and robloxcfg.flag(None, "Fullscreen") is None
    path = tmp_path / robloxcfg.FILE_NAME
    path.write_text(SAMPLE, encoding="utf-8")
    assert robloxcfg.read(path)["Fullscreen"] == "true"
    assert robloxcfg.read(tmp_path / "nope.xml") is None


def test_settings_file_never_expands_entities(tmp_path):
    # An XML bomb or an external entity is just text to a pattern match: nothing gets expanded or fetched.
    bomb = ('<!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">'
            '<!ENTITY x SYSTEM "https://example.invalid/x">]>'
            '<r><bool name="UiNavigationKeyBindEnabled">&b;</bool><string name="Leak">&x;</string></r>')
    path = tmp_path / robloxcfg.FILE_NAME
    path.write_text(bomb, encoding="utf-8")
    values = robloxcfg.read(path)
    assert values == {"UiNavigationKeyBindEnabled": "&b;", "Leak": "&x;"}
    assert robloxcfg.flag(values, robloxcfg.UI_NAVIGATION) is False


def test_settings_file_that_is_too_big_is_ignored(tmp_path):
    path = tmp_path / robloxcfg.FILE_NAME
    path.write_text(SAMPLE + " " * (robloxcfg.MAX_BYTES + 1), encoding="utf-8")
    assert robloxcfg.read(path) is None


def test_game_checks_match_the_shake_mode():
    off = robloxcfg.parse(SAMPLE)
    on = dict(off, UiNavigationKeyBindEnabled="true")
    assert [f.level for f in health.game_checks(_get({"shake.mode": "navigation"}), off)] == [health.FAIL]
    assert [f.level for f in health.game_checks(_get(), off)] == [health.WARN]
    assert [f.level for f in health.game_checks(_get({"shake.mode": "navigation"}), on)] == [health.OK]
    assert [f.level for f in health.game_checks(_get(), None)] == [health.INFO]
    assert all(f.level == health.INFO for f in health.fisch_checklist())


def test_start_problems_only_list_what_blocks_fishing():
    off = robloxcfg.parse(SAMPLE)
    assert health.start_problems(_get(), roblox=1, cfg=off) == []          # a WARN never blocks
    assert health.start_problems(_get(), roblox=1, cfg=None) == []
    titles = [f.title for f in health.start_problems(_get({"shake.mode": "navigation"}), roblox=0, cfg=off)]
    assert titles == ["Roblox isn't open", "Roblox's UI Navigation Toggle is off"]


class _Live(FishingEngine):
    """Stands in for the real engine: counts starts, never touches input."""
    def __init__(self):
        super().__init__()
        self.starts = 0

    def start(self):
        self.starts += 1


def test_controller_refuses_to_start_with_a_problem():
    profile = {"safety": {"check_on_start": True, "idle_timeout_s": 120}}
    eng = _Live()
    ctl = SessionController(eng, lambda: ("Default", profile))
    blocked = []
    ctl.start_blocked.connect(blocked.append)
    ctl.preflight = lambda: [health.Finding(health.FAIL, "Roblox isn't open", "Open it.")]
    ctl.start()
    assert not ctl.running and eng.starts == 0 and blocked and blocked[0][0].title == "Roblox isn't open"

    profile["safety"]["check_on_start"] = False                             # turned off: starts anyway
    ctl.start()
    assert ctl.running and eng.starts == 1
    ctl.stop()

    profile["safety"]["check_on_start"] = True
    ctl.preflight = lambda: (_ for _ in ()).throw(RuntimeError("boom"))     # a broken check never blocks
    ctl.start()
    assert ctl.running
    ctl.stop()


def test_demo_never_needs_the_game():
    ctl = SessionController(DemoEngine(), lambda: ("Default", {"safety": {}}))
    ctl.preflight = lambda: [health.Finding(health.FAIL, "Roblox isn't open")]
    ctl.start()
    assert ctl.running
    ctl.stop()
