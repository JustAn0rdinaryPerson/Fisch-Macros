"""Server event alerts: banner matching, the cheap text check, the watcher's timing rules and the UI."""
import time

import cv2
import numpy as np
import pytest

from fisch_macro.core import events
from fisch_macro.core.events import OTHER, EventWatcher, WatchOptions


# ------------------------------------------------------------------ matching
@pytest.mark.parametrize("text, expected", [
    ("A Megalodon has been spotted past Ancient Isle!", "megalodon"),
    ("An Ancient Megalodon has been spotted past Ancient Isle!", "megalodon"),
    ("A strange whirlpool has opened.", "strange_whirlpool"),
    ("Santa has arrived near Terrapin Island!", "santa"),
    ("A The Kraken has been spotted in Atlantis!", "kraken"),
    ("A Great White Shark has been spotted near Moosewood!", "shark_hunt"),
    ("A Colossal Ethereal Dragon Hunt has begun!", "colossal_dragon"),
    ("A Goldstorm has struck! (Improved Sell Rate & Golden Finds Globally)", "admin"),
    ("MAYHEM HAS BEGUN! (START FISHING ANYWHERE!)", "admin"),
    ("Orca Migration has begun!", "whale_migrations"),
    ("A Meteor has struck the Ancient Isle!", "meteors"),
    ("A Megalodcn has been spotted past Ancient Isle!", "megalodon"),      # one letter misread by OCR
])
def test_known_banners_match(text, expected):
    assert expected in [d.event for d in events.match(text)]


def test_end_messages_and_noise_do_not_alert():
    assert events.match("[Skeletal Leviathan Hunt] The Skeletal Leviathan got away...") == []
    assert events.match("The Wyvern got away...") == []
    assert events.match("") == []
    assert events.match("SW S SE") == []


def test_unknown_banner_is_other_and_lines_split():
    found = events.match("Santa has arrived near Terrapin Island!\n[Talk to Santa]\nA new sea creature rises up today")
    assert [d.event for d in found] == ["santa", OTHER]
    assert found[1].text == "A new sea creature rises up today"


def test_catalog_ids_are_unique_and_grouped():
    ids = events.ids()
    assert len(ids) == len(set(ids))
    groups = {g for g, _t in events.groups()}
    assert all(e.group in groups for e in events.catalog())
    assert all(e.phrases for e in events.catalog())


def test_default_alert_events_exist():
    from fisch_macro.settings import schema
    s = schema.setting("alerts.events")
    assert s.coerce(s.default) == s.default
    assert s.coerce(["admin", "megalodon", "no_such_event", "admin"]) == ["megalodon", "admin"]
    with pytest.raises(ValueError):
        s.coerce("megalodon")


# ------------------------------------------------------------------- pixels
def scene(seed=1):
    """A colorful, uneven game-like background for the banner strip."""
    rng = np.random.default_rng(seed)
    h, w = events.BANNER_BOX[3], events.BANNER_BOX[2]
    x = np.linspace(0, 1, w)[None, :, None]
    img = (np.array([40, 160, 230]) * x + np.array([150, 40, 90]) * (1 - x)).repeat(h, 0)
    return np.clip(img + rng.normal(0, 8, img.shape), 0, 255).astype(np.uint8)


def draw_banner(img, lines):
    """White text with the thin dark outline the game draws around it."""
    text = np.zeros(img.shape[:2], np.uint8)
    for i, line in enumerate(lines):
        size = cv2.getTextSize(line, cv2.FONT_HERSHEY_DUPLEX, 1.1, 2)[0]
        org = ((img.shape[1] - size[0]) // 2, 40 + i * 42)
        cv2.putText(text, line, org, cv2.FONT_HERSHEY_DUPLEX, 1.1, 255, 2, cv2.LINE_8)
    outline = cv2.dilate(text, np.ones((5, 5), np.uint8))
    out = img.copy()
    out[outline > 0] = (30, 30, 30)
    out[text > 0] = (255, 255, 255)
    return out


def test_text_check_finds_banners_and_ignores_scenery():
    bg = scene()
    assert not events.has_text(events.text_mask(bg))
    snow = np.full_like(bg, 235)
    assert not events.has_text(events.text_mask(snow))
    sparkles = bg.copy()
    rng = np.random.default_rng(3)
    for _ in range(120):
        x, y = rng.integers(0, bg.shape[1] - 4), rng.integers(0, bg.shape[0] - 4)
        sparkles[y:y + 3, x:x + 3] = 255
    assert not events.has_text(events.text_mask(sparkles))
    assert events.has_text(events.text_mask(draw_banner(bg, ["Hawaii is reborn!"])))
    a = events.signature(events.text_mask(draw_banner(bg, ["A Megalodon has been spotted!"])))
    b = events.signature(events.text_mask(draw_banner(bg, ["A Megalodon has been spotted!", "A Blizzard has begun"])))
    assert events.changed(None, a) and events.changed(a, b) and not events.changed(a, a.copy())


def test_banner_region_scales_and_centers():
    assert events.banner_region([0, 0, 1920, 1080], 1.0) == [400, 48, 1120, 190]
    x, y, w, h = events.banner_region([100, 50, 2560, 1440], 1440 / 1080)
    assert abs((x + w / 2) - (100 + 1280)) <= 1 and y == 50 + 64


# ------------------------------------------------------------------ watcher
class FakeGrabber:
    def __init__(self):
        self.frame = scene()
        self.grabs = 0

    def grab(self, region):
        self.grabs += 1
        return self.frame


class FakeReader:
    available = True

    def __init__(self):
        self.text = ""
        self.calls = 0

    def read(self, img, sep=" "):
        self.calls += 1
        return self.text


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_watcher(picked=("megalodon",), other=False, busy=lambda: False, region=([0, 0, 1920, 1080], 1.0)):
    got, reader, clock = [], FakeReader(), Clock()
    w = EventWatcher(got.append, lambda: region, busy, WatchOptions(1.5, frozenset(picked), other, 300),
                     reader_factory=lambda: reader, clock=clock)
    return w, got, reader, clock


def test_watcher_alerts_once_per_banner_and_respects_cooldown():
    w, got, reader, clock = make_watcher()
    g = FakeGrabber()
    assert w.step(g) == [] and reader.calls == 0            # nothing on screen: no OCR at all
    g.frame = draw_banner(scene(), ["A Megalodon has been spotted!"])
    reader.text = "A Megalodon has been spotted past Ancient Isle!"
    assert [d.event for d in w.step(g)] == ["megalodon"]
    w.step(g)
    assert reader.calls == 1 and len(got) == 1              # same banner still up: not read again
    g.frame = scene()
    w.step(g)
    g.frame = draw_banner(scene(), ["A Megalodon has been spotted!"])
    clock.t += 60
    w.step(g)
    assert len(got) == 1                                     # within the 5 minute cooldown
    g.frame = scene()
    w.step(g)
    g.frame = draw_banner(scene(), ["A Megalodon has been spotted!"])
    clock.t += 400
    w.step(g)
    assert len(got) == 2


def test_watcher_skips_unpicked_events_and_other_only_when_asked():
    w, got, reader, _clock = make_watcher(picked=("kraken",))
    g = FakeGrabber()
    g.frame = draw_banner(scene(), ["Something new happened here"])
    reader.text = "A Megalodon has been spotted!\nSomething new is happening near you"
    w.step(g)
    assert got == []
    w2, got2, reader2, _c = make_watcher(picked=("kraken",), other=True)
    reader2.text = reader.text
    w2.step(g)
    assert [d.event for d in got2] == [OTHER]


def test_watcher_reads_nothing_while_fishing_is_busy_and_catches_up_after():
    busy = {"on": True}
    w, got, reader, _clock = make_watcher(busy=lambda: busy["on"])
    g = FakeGrabber()
    g.frame = draw_banner(scene(), ["A Megalodon has been spotted!"])
    reader.text = "A Megalodon has been spotted past Ancient Isle!"
    w.step(g)
    grabs = g.grabs
    w.step(g)
    w.step(g)
    assert reader.calls == 0 and got == []
    assert g.grabs == grabs                                  # holding a banner: not even grabbing while busy
    busy["on"] = False
    g.frame = scene()                                        # the banner is gone by the time the reel ends
    w.step(g)
    assert [d.event for d in got] == ["megalodon"]


def test_watcher_idles_when_roblox_is_not_in_front():
    w, got, reader, _clock = make_watcher(region=None)
    w.region = lambda: None
    g = FakeGrabber()
    assert w.step(g) == [] and g.grabs == 0


def test_watcher_thread_starts_and_stops():
    got = []
    w = EventWatcher(got.append, lambda: None, lambda: False, WatchOptions(interval_s=0.05),
                     grabber_factory=FakeGrabber, reader_factory=FakeReader)
    w.start()
    assert w.running
    time.sleep(0.1)
    w.stop()
    assert not w.running


# ----------------------------------------------------------------------- UI
class FakeNotifier:
    def __init__(self, url="https://discord.com/api/webhooks/123456/" + "a" * 40):
        self.url = url
        self.posted = []

    def loader(self):
        return self.url

    def post(self, text, on_result=None, wait=False):
        if not self.url:
            return False
        self.posted.append((text, wait))
        if on_result:
            on_result(True, "Sent.")
        return True


class FakeWatcher:
    instances = []

    def __init__(self, on_event, region, busy, options):
        self.on_event, self.busy, self.options = on_event, busy, options
        self.started = self.stopped = False
        FakeWatcher.instances.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


def test_alerts_controller_follows_settings_and_session(home, qapp):
    from fisch_macro.core.state import MacroState
    from fisch_macro.ui.alerts import AlertsController
    from fisch_macro.ui.context import AppContext

    ctx = AppContext()
    ctx.notifier = FakeNotifier()
    FakeWatcher.instances.clear()
    ac = AlertsController(ctx, ctx, watcher_factory=FakeWatcher)
    ac.sync()
    assert FakeWatcher.instances == [] and ac.status == "Off"
    ctx.set("alerts.enabled", True)
    assert FakeWatcher.instances == []                      # "only while fishing" by default
    ctx.set("alerts.when", "always")
    watcher = FakeWatcher.instances[-1]
    assert watcher.started and "megalodon" in watcher.options.picked
    ctx.set("alerts.events", ["kraken"])
    assert watcher.options.picked == frozenset({"kraken"})
    ac._on_state(MacroState.REELING)
    assert watcher.busy()
    ac._on_state(MacroState.WAITING)
    assert not watcher.busy()
    seen = []
    ac.alerted.connect(seen.append)
    watcher.on_event(events.Detected("kraken", "Kraken Hunt", "A The Kraken has been spotted in Atlantis!"))
    qapp.processEvents()
    assert seen and ac.recent[0][1].event == "kraken"
    text, wait = ctx.notifier.posted[-1]                    # alerts go to Discord, queued if needed
    assert wait and text.startswith("**Kraken Hunt** in your server.") and "spotted in Atlantis" in text
    assert not hasattr(ac, "_tray")                         # no Windows notifications
    ctx.set("alerts.enabled", False)
    assert watcher.stopped
    ac.shutdown()


def test_alerts_page_and_event_dialog(home, qapp):
    from PySide6.QtCore import Qt
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.event_picker import EventDialog
    from fisch_macro.ui.pages.discord import discord_page

    ctx = AppContext()
    ctx.notifier = FakeNotifier()
    page = discord_page(ctx)
    ctx.alerts.test()
    qapp.processEvents()
    assert page.recent_list.count() == 1
    assert ctx.notifier.posted[0][0].startswith("**Test alert from Fischy Macro:**")
    assert page.sent_label.text() == "Sent to Discord."
    ctx.notifier.url = ""                                   # no webhook saved: says so instead of failing quietly
    assert not ctx.alerts.test()
    qapp.processEvents()
    assert "no webhook is saved" in page.sent_label.text()
    assert "events" in page.block.rows["alerts.events"].__dict__
    dlg = EventDialog(["megalodon"])
    assert dlg.picked() == ["megalodon"]
    dlg.items["kraken"].setCheckState(0, Qt.Checked)
    dlg.search.setText("whirl")
    dlg._set_all(Qt.Checked)                                # only ticks what the search shows
    assert dlg.picked() == ["megalodon", "kraken", "strange_whirlpool"]


def test_banner_text_cannot_format_the_discord_message():
    from fisch_macro.ui.alerts import _plain
    assert _plain("**Big** [link](http://x) > quote") == r"\*\*Big\*\* \[link\]\(http://x\) \> quote"
    assert "\n" not in _plain("two\nlines")
