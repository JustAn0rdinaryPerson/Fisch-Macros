"""Health check: setup findings and the watch's plain-language results."""
import numpy as np

from fisch_macro.core import health


def _get(over=None):
    vals = {"detection.resolution": "1920x1080", "detection.follow_window": False, "rod.name": "Steady Rod",
            "detection.reel_region": [0, 0, 0, 0], "detection.color_tolerance": 25,
            "casting.perfect_color": "#81FF75", "detection.shake_button_color": "#FFFFFF",
            "detection.fish_line_color": "#454958"}
    vals.update(over or {})
    return vals.get


def titles(fs):
    return {f.title: f.level for f in fs}


def test_setup_checks_explain_each_problem():
    fs = titles(health.setup_checks(_get(), calibrated=True, roblox=1, rect=(0, 0, 1920, 1080)))
    assert fs == {"Roblox found": "ok", "Rod calibrated": "ok"}
    fs = titles(health.setup_checks(_get({"rod.name": "", "detection.reel_region": [0, 0, 500, 300]}),
                                    calibrated=False, demo=True, hotkeys_ok=False,
                                    roblox=1, rect=(0, 0, 1280, 720)))
    assert fs["Roblox's size doesn't match the Resolution preset"] == "warn"
    assert {"Fishing mode is Demo", "No rod picked", "This rod isn't calibrated",
            "Hotkeys only work while this app is focused", "The Reel bar area looks too tall"} <= set(fs)
    fs = titles(health.setup_checks(_get(), calibrated=True, preset_pending=True, roblox=1, rect=None))
    assert fs["Roblox is minimized"] == "warn" and "This rod runs on a preset" in fs


def test_watch_reports_what_it_saw_and_never_crashes():
    from tests.reelbench import STYLES, simulate
    frames = [img for img, _b, _f in simulate(STYLES[0], "water", 12, 0)]
    frames += [np.zeros((1080, 1920, 3), np.uint8)] * 4
    it = iter(frames)
    results = []
    w = health.Watch(_get(), results.append, seconds=60, grab=lambda: (next(it), 1.0))
    w.start()
    w.join(30)
    fs = titles(results[0])
    assert fs.get("Couldn't take pictures of the screen") == "fail"     # ran out of frames: StopIteration
    s = health.Seen(frames=10, track=10, bar=10, fish=10, power_bar=3, power_green=1, shake=2)
    assert all(f.level == "ok" for f in health.explain(s))
    s = health.Seen(frames=10, track=10, bar=2, fish=9)
    fs = health.explain(s)
    assert any("not read well" in f.title and "your bar" in f.detail for f in fs)
    assert any("power bar not seen" in f.title for f in fs)


def test_watch_reads_reel_frames():
    from tests.reelbench import STYLES, simulate
    seen = health.Seen()
    for img, _b, _f in simulate(STYLES[0], "water", 10, 1):
        seen.add(img, _get(), 1.0)
    assert seen.frames == 10 and seen.track >= 8


def test_health_page_runs(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.health import HealthPage
    page = HealthPage(AppContext())
    assert page.check_setup()
    assert "Roblox" in page.setup_result.text()
