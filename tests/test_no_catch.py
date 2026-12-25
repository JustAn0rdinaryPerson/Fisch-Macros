"""One Discord alert when the macro keeps fishing but catches nothing (Alerts > Safety & goals)."""
import time

import pytest

from fisch_macro.core.engine import FishingEngine, SessionController
from fisch_macro.core.stats import CatchRecord


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now


@pytest.fixture
def session(qapp, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(time, "time", clock.time)
    safety = {"no_catch_alert_min": 5, "idle_timeout_s": 120, "max_failed_in_row": 0}
    ctl = SessionController(FishingEngine(), lambda: ("Default", {"safety": safety}))
    alerts = []
    ctl.no_catch.connect(alerts.append)

    def fish(minutes, catch=None):
        """Casts go on (so the idle failsafe stays quiet), then maybe a catch or a lost fish."""
        for _ in range(int(minutes * 6)):
            clock.now += 10
            ctl._on_activity()
            ctl._on_tick()
        if catch is not None:
            ctl._on_catch(CatchRecord(clock.now, catch))
    ctl.fish, ctl.alerts, ctl.safety, ctl.fake_clock = fish, alerts, safety, clock
    yield ctl
    ctl.stop()


def test_one_alert_per_dry_spell(session):
    session.start()
    session.fish(4.5)
    assert session.alerts == []
    session.fish(60)
    assert session.alerts == [5] and session.running        # said once, and it keeps fishing
    session.fish(0, catch=True)
    session.fish(4.5)
    assert session.alerts == [5]
    session.fish(1)
    assert session.alerts == [5, 5]


def test_catches_put_it_off_and_lost_fish_do_not(session):
    session.start()
    for _ in range(5):
        session.fish(3, catch=True)
    assert session.alerts == []
    session.fish(3, catch=False)
    session.fish(3)
    assert session.alerts == [5]


def test_paused_time_does_not_count(session):
    session.start()
    session.fish(3)
    session.toggle_pause()
    session.fake_clock.now += 3600
    session._on_tick()
    session.toggle_pause()
    session.fish(1.5)
    assert session.alerts == []
    session.fish(1)
    assert session.alerts == [5]


def test_a_new_session_and_reset_stats_start_over(session):
    session.start()
    session.fish(4)
    session.reset_stats()
    session.fish(4)
    session.stop()
    session.start()
    session.fish(4)
    assert session.alerts == []


def test_can_be_turned_off_and_stays_quiet_in_a_terminus_run(session):
    session.safety["no_catch_alert_min"] = 0
    session.start()
    session.fish(30)
    session.stop()
    session.safety["no_catch_alert_min"] = 5
    session.start(terminus=True)
    session.fish(30)
    assert session.alerts == []


def test_it_goes_to_macro_status_or_else_event_alerts(home, qapp, monkeypatch):
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    hub, posted = ctx.discord.hub, []
    monkeypatch.setattr(hub, "post", lambda text, on_result=None, wait=False, channel="alerts":
                        posted.append((channel, text)) or True)
    monkeypatch.setattr(hub, "bot_on", lambda channel: hub.enabled.get(channel, True))
    monkeypatch.setattr(ctx.controller.engine, "demo", False, raising=False)
    ctx.controller.stats.rod = "Halibut Harpoon"
    ctx.controller.no_catch.emit(5)
    assert posted[-1][0] == "status" and "5 minutes" in posted[-1][1] and "Halibut Harpoon" in posted[-1][1]
    hub.enabled["status"] = False
    ctx.controller.no_catch.emit(5)
    assert posted[-1][0] == "alerts" and len(posted) == 2
    ctx.controller.engine.demo = True
    ctx.controller.no_catch.emit(5)
    assert len(posted) == 2                                  # demo sessions stay out
    hub.shutdown()
