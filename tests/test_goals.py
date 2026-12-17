"""Session goals and Discord alerts: fish goals, safe webhook handling, alert messages."""
import json

import pytest

from fisch_macro import notify
from fisch_macro.core.engine import goal_fish
from fisch_macro.core.stats import CatchRecord

HOOK = "https://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz_-ABCDEF"


def test_fish_goals():
    goals = {"stop_on_fish": "megalodon, Ancient Kraken", "stop_over_kg": 500}
    assert goal_fish(goals, CatchRecord(0, True, fish="Phantom Megalodon")) == "caught Phantom Megalodon"
    assert goal_fish(goals, CatchRecord(0, False, fish="Megalodon")) == ""       # a lost fish isn't a goal
    assert goal_fish(goals, CatchRecord(0, True, fish="Cod", kg=12)) == ""
    assert "600 kg" in goal_fish(goals, CatchRecord(0, True, fish="Cod", kg=600))
    assert goal_fish({}, CatchRecord(0, True, fish="Cod", kg=600)) == ""


@pytest.mark.parametrize("url", [
    "http://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz",   # not HTTPS
    "https://evil.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz",
    "https://discord.com.evil.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz",
    "https://discord.com/api/webhooks/123/short", "https://discord.com/api/webhooks/1234567/" + "a" * 30 + "/../x",
    "file:///C:/x", "",
])
def test_only_discord_webhooks_are_accepted(url, home):
    assert not notify.valid(url)
    with pytest.raises(notify.NotifyError):
        notify.save_webhook(url)
    with pytest.raises(notify.NotifyError):
        notify.send(url, "hi")


def test_webhook_is_stored_outside_settings_and_masked(home):
    from fisch_macro import paths
    assert notify.load_webhook() == ""
    notify.save_webhook("  " + HOOK + " ")
    assert notify.load_webhook() == HOOK
    assert "abcdefghij" not in notify.masked(HOOK)
    assert not (paths.data_dir() / "settings.toml").exists() or "webhooks" not in \
        (paths.data_dir() / "settings.toml").read_text()
    notify.forget_webhook()
    assert notify.load_webhook() == ""


def test_payload_never_pings():
    d = json.loads(notify.payload("@everyone caught a fish"))
    assert d["allowed_mentions"] == {"parse": []} and "@everyone" not in d["content"]


def test_notifier_sends_in_background_and_spaces_messages():
    import threading
    sent, done = [], threading.Event()
    n = notify.Notifier(sender=lambda url, text: sent.append((url, text)), loader=lambda: HOOK)
    assert n.post("one", lambda ok, msg: done.set())
    done.wait(5)
    assert sent == [(HOOK, "one")]
    assert not n.post("two")                         # too soon after the last one
    assert notify.Notifier(sender=lambda u, t: None, loader=lambda: HOOK).post("x")


def test_notifier_can_queue_instead_of_dropping(monkeypatch):
    import threading
    monkeypatch.setattr(notify, "MIN_GAP_S", 0.2)
    sent, done = [], threading.Event()

    def sender(url, text):
        sent.append(text)
        if len(sent) == 2:
            done.set()
    n = notify.Notifier(sender=sender, loader=lambda: HOOK)
    assert n.post("first")
    assert not n.post("dropped")                     # too soon, and not asked to wait
    assert n.post("queued", wait=True)               # too soon, so sent a moment later instead
    assert done.wait(5) and sent == ["first", "queued"]
    monkeypatch.setattr(notify, "MAX_WAIT_S", 0.0)
    assert not n.post("too far back", wait=True)     # never piles up a long backlog
    assert not notify.Notifier(sender=lambda u, t: None, loader=lambda: "").post("x")


def test_session_end_sends_alert_only_when_asked(home, qapp):
    from fisch_macro.core.stats import SessionStats
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    posted = []

    class Fake:
        def post(self, text, on_result=None, wait=False):
            posted.append(text)
            return True
    ctx.notifier = Fake()
    stats = SessionStats(rod="Steady Rod")
    assert not ctx.alert_discord(stats, "reached 10 catches")          # off by default
    ctx.set("goals.discord", "goals")
    ctx.controller.goal_reached = False
    assert not ctx.alert_discord(stats, "stopped by you")
    ctx.controller.goal_reached = True
    assert ctx.alert_discord(stats, "caught Megalodon")
    assert posted and posted[0].startswith("**Goal reached:** caught Megalodon")
    ctx.set("goals.stop_on_fish", "  Megalodon,\n  Kraken ")
    assert ctx.get("goals.stop_on_fish") == "Megalodon, Kraken"


def test_safety_page_points_to_discord_and_everything_webhook_is_the_main_one(home, qapp):
    from fisch_macro import notify
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.discord import discord_page
    from fisch_macro.ui.pages.info import safety_page
    ctx = AppContext()
    safety_page(ctx)
    page = discord_page(ctx)
    assert page.hook_kinds.currentData() == notify.EVERYTHING
    page.hook_edit.setText("not a webhook")
    page.hook_save.click()
    assert "isn't a Discord webhook" in page.hook_status.text()
    page.hook_edit.setText(HOOK)
    page.hook_save.click()
    assert "••••••" in page.hook_list.text() and page.hook_edit.text() == ""
    assert notify.load_webhook() == HOOK                     # the same webhook the stop and goal alerts use
    ctx.discord.hub.shutdown()
