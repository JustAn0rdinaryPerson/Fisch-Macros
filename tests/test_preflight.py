"""The Start check: real fishing doesn't start while something it needs is missing."""
from fisch_macro.core import health
from fisch_macro.core.engine import DemoEngine, FishingEngine, SessionController

def test_start_problems_only_list_what_blocks_fishing():
    get = {}.get
    assert health.start_problems(get, roblox=1) == []
    assert [f.title for f in health.start_problems(get, roblox=0)] == ["Roblox isn't open"]
    assert all(f.level == health.INFO for f in health.fisch_checklist())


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
