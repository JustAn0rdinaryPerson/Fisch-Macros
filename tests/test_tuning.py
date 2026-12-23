"""Self-tuning: mistake detection, bounded learning, rollback, lock, saving, and reading fish names."""
import json

import cv2
import numpy as np

import fakegame as fg
from fisch_macro.core import catchinfo, tuning
from fisch_macro.core.history import History
from fisch_macro.core.stats import CatchRecord
from fisch_macro.core.tuning import LearningStore, ReelReport, ReelWatcher, RodTuner

PROFILE = {"rod": {"name": "Rapid Rod", "enchant": "Hasty", "secondary_enchant": ""},
           "reel": {"sensitivity": 0.5, "prediction": 0.2, "dead_zone_px": 8},
           "learning": {"mode": "learn", "speed": "normal"}}
TRACK = (571, 1349)


def play(watcher, fish, bar_center, dt=1 / 60, bar_w=200):
    for i, (f, b) in enumerate(zip(fish, bar_center)):
        watcher.update(i * dt, f, b - bar_w / 2, b + bar_w / 2, False, *TRACK)


def test_overshoot_is_the_bar_going_past_the_fish():
    w = ReelWatcher()
    fish = [900] * 60
    bar = [900 + 8 * i for i in range(60)]          # bar runs right, away from a still fish
    play(w, fish, bar)
    rep = w.report()
    assert rep.overshoots == 1 and rep.slow == 0


def test_too_slow_is_the_fish_outrunning_the_bar():
    w = ReelWatcher()
    fish = [900 + 12 * i for i in range(60)]        # fish darts right
    bar = [900 + 4 * i for i in range(60)]          # bar follows, but too slowly
    play(w, fish, bar)
    rep = w.report()
    assert rep.slow == 1 and rep.overshoots == 0
    assert rep.kind == "fast"


def test_fish_kinds():
    calm = ReelWatcher()
    play(calm, [900 + i for i in range(60)], [900] * 60)
    assert calm.report().kind == "calm"
    jumpy = ReelWatcher()
    play(jumpy, [900 + (60 if (i // 6) % 2 else -60) + i for i in range(120)], [900] * 120)
    assert jumpy.report().kind == "erratic"


def report(over=0, slow=0, kind="calm", inside=0.7, toggles=2.0):
    return ReelReport(reel_s=10, frames=300, inside_frac=inside, overshoots=over, slow=slow,
                      toggles_per_s=toggles, kind=kind, bar_frac=0.4)


def test_learning_moves_against_the_mistake_and_stays_in_bounds(tmp_path):
    store = LearningStore(tmp_path / "learned.json")
    t = RodTuner(store, "Main", PROFILE)
    t.learn_reel(report(over=5), True)
    assert t.reel_params("calm")["sensitivity"] < 0.5
    assert t.reel_params("calm")["prediction"] > 0.2
    t.learn_reel(report(slow=5, kind="fast"), True)
    assert t.reel_params("fast")["sensitivity"] > 0.5
    for _ in range(200):
        t.learn_reel(report(over=9), False)
    p = t.reel_params("calm")
    assert p["sensitivity"] >= 0.5 * tuning.SENS_FACTOR[0] - 1e-9
    assert p["prediction"] <= 0.2 + tuning.PRED_OFFSET[1] + 1e-9
    assert t.reel_params("erratic")["sensitivity"] == 0.5       # untouched kind


def test_twitching_widens_the_dead_zone(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE)
    t.learn_reel(report(inside=0.95, toggles=15), True)
    assert t.reel_params("calm")["dead_zone_px"] > 8


def test_goes_back_to_the_best_values_when_catches_drop(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE)
    for _ in range(6):
        t.learn_reel(report(), True)                            # all caught, nothing to fix
    best = t.state.reel["calm"].values()
    for _ in range(12):
        t.learn_reel(report(over=9), False)                     # it goes wrong
        if t.state.reel["calm"].values() == best:
            break
    assert t.state.reel["calm"].values() == best


def test_locked_and_off(tmp_path):
    store = LearningStore(tmp_path / "l.json")
    t = RodTuner(store, "Main", PROFILE)
    t.learn_reel(report(over=5), True)
    learned = t.reel_params("calm")
    locked = RodTuner(store, "Main", dict(PROFILE, learning={"mode": "locked"}))
    locked.learn_reel(report(slow=9), True)
    assert locked.reel_params("calm") == learned                # used, not changed
    off = RodTuner(store, "Main", dict(PROFILE, learning={"mode": "off"}))
    assert off.reel_params("calm") == {"sensitivity": 0.5, "prediction": 0.2, "dead_zone_px": 8}


def test_unknown_kind_starts_from_the_average(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE)
    assert t.reel_params(None)["sensitivity"] == 0.5
    t.learn_reel(report(over=5), True)
    assert t.reel_params(None)["sensitivity"] < 0.5


def test_cast_timing(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE)
    assert t.perfect_pause_s(0.07) == 0.07
    t.learn_cast(False, "drop")
    assert t.perfect_pause_s(0.07) < 0.07
    for _ in range(50):
        t.learn_cast(False, "pause")
    assert t.perfect_pause_s(0.07) == tuning.PAUSE_S[1]
    assert t.state.cast.casts == 51 and t.state.cast.perfect == 0


def test_saved_reset_and_bad_files(tmp_path):
    path = tmp_path / "learned.json"
    store = LearningStore(path)
    t = RodTuner(store, "Main", PROFILE)
    t.learn_reel(report(over=5), True)
    t.record_fish("Christmas Tree Trout", 2.3, True, report())
    store.flush()
    again = LearningStore(path)
    st = again.peek("Main", tuning.combo_key(PROFILE))
    assert st.reel["calm"].reels == 1 and st.fish["Christmas Tree Trout"].heaviest_kg == 2.3
    # Other rod + enchant combinations are kept apart.
    other = dict(PROFILE, rod={"name": "Flimsy Rod", "enchant": "", "secondary_enchant": ""})
    assert again.peek("Main", tuning.combo_key(other)) is None
    # Hand edits outside the bounds are pulled back in.
    raw = json.loads(path.read_text())
    raw["profiles"]["Main"][tuning.combo_key(PROFILE)]["reel"]["calm"]["sens_factor"] = 50
    path.write_text(json.dumps(raw))
    assert LearningStore(path).peek("Main", tuning.combo_key(PROFILE)).reel["calm"].sens_factor == 2.0
    again.reset("Main")
    assert LearningStore(path).peek("Main", tuning.combo_key(PROFILE)) is None
    path.write_text("{not json")
    assert LearningStore(path).data == {}
    assert path.with_suffix(".json.bad").exists()


def test_calibration_ends_with_colors_measured_both_ways(tmp_path):
    # The reel gives the fish line's color as numbers, the learned look as "#RRGGBB": sorting the
    # two together crashed the end of every such calibration, and its colors were lost.
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE, calibrating=True)
    for c in [(70, 73, 88), "#464958", (71, 73, 88), "#FFFFFF"]:
        t.sample("detection.fish_line_color", c)
    for bad in ("red", "#12", None, (1, 2), (1, 2, 300), ("a", 2, 3), 5):
        t.sample("detection.shake_button_color", bad)               # not colors: left out
    assert t.finish_calibration() == {"detection.fish_line_color": "#474958"}
    assert t.state.calibrated_at


def test_calibration_takes_the_median_color(tmp_path):
    t = RodTuner(LearningStore(tmp_path / "l.json"), "Main", PROFILE, calibrating=True)
    for c in [(60, 68, 90), (62, 68, 90), (200, 0, 0), (61, 69, 91)]:
        t.sample("detection.shake_button_color", c)
    t.sample("detection.fish_line_color", (1, 2, 3))            # too few to trust
    assert t.finish_calibration() == {"detection.shake_button_color": "#3E445A"}
    assert t.state.calibrated_at > 0


def test_reads_the_catch_message():
    assert catchinfo.parse("You just caught a Holiday Bait Crate at 8kg! (1/974) Received x3 Shrimp!").name \
        == "Holiday Bait Crate"
    info = catchinfo.parse("Received x1 Fish Head!\nYou just caught a\nChristmas Tree Trout at 2.3 kg! (1/15)")
    assert (info.name, info.kg) == ("Christmas Tree Trout", 2.3)
    assert catchinfo.parse("You just caught an Eel at 1,204.5kg!").kg == 1204.5
    assert catchinfo.parse("Your catch streak of 62 has ended") is None
    assert catchinfo.message_region([0, 0, 1920, 1080], 1.0) == [360, 760, 1200, 200]


def test_catch_message_cleanup_keeps_outlined_text_only():
    img = np.full((200, 1200, 3), 245, np.uint8)               # bright snow behind
    letters = np.zeros((200, 1200), np.uint8)
    cv2.putText(letters, "You just caught a Trout", (200, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 255, 2)
    img[cv2.dilate(letters, np.ones((5, 5), np.uint8)) > 0] = 20          # the dark outline
    img[letters > 0] = 250                                                # white letters
    out = catchinfo.prepare(img)
    assert out.shape == (400, 2400)
    assert (out[:100] == 255).all()                             # the plain snow is not mistaken for text
    assert (out[150:220] == 0).any()                            # the letters are kept
    assert not catchinfo.Reader().available or True             # never raises off Windows


def test_calibration_color_helpers():
    img = fg.scene()
    fg.shake_button(img, 300, 200)
    from fisch_macro.core import vision
    box = vision.find_shake_buttons(img, "#3E445A", 25)[0]
    assert vision.disk_color(img, box) == (62, 68, 90)
    fg.reel(img, 851, 1200)
    r = vision.find_reel(img, "#454958", 25)
    assert vision.fish_line_color(img, r.track, r.fish_x) == (69, 73, 88)


def test_fish_by_rod(tmp_path):
    h = History(tmp_path / "h.db")
    for fish, ok, kg in [("Trout", True, 2.0), ("Trout", True, 3.5), ("", False, None), ("Eel", True, 1.0)]:
        h.add_catch(CatchRecord(1.0, ok, reel_s=4, fish=fish, kg=kg, mistakes={"overshoot": 1}),
                    "Main", "Rapid Rod", "Hasty", False)
    rows = h.fish_by_rod()
    assert [(r.fish, r.caught, r.lost) for r in rows] == [("Trout", 2, 0), ("Eel", 1, 0), ("(name not read)", 0, 1)]
    assert rows[0].heaviest_kg == 3.5
    assert h.fish_by_rod(profile="Other") == []


def test_calibration_run_stops_after_its_catches_in_a_row_and_saves_colors(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.fishing import LearningPanel
    ctx = AppContext()
    ctx.set("learning.calibration_streak", 3)
    ended = []
    ctx.controller.calibration_ended.connect(lambda t, done: ended.append(done))
    # Drive the controller by hand instead of the real screen.
    ctx.controller.engine.start = lambda: None
    ctx.controller.engine.stop = lambda: None
    ctx.controller.preflight = None         # no Roblox here; the Start check has its own tests
    ctx.controller.start(calibrate=True)
    tuner = ctx.controller.tuner
    assert tuner is not None and tuner.calibrating
    for c in [(62, 68, 90)] * 3:
        tuner.sample("detection.shake_button_color", c)
    tuner.learn_reel(report(over=4), True)
    tuner.record_fish("Trout", 2.0, True, report())
    progress = []
    ctx.calibration_progress.connect(lambda info: progress.append(dict(info)))
    ctx.controller._on_catch(CatchRecord(1.0, True, reel_s=3, fish="Trout", kg=2.0, kind="calm"))
    ctx.controller._on_catch(CatchRecord(1.5, False, reel_s=3))       # a miss starts the count again
    ctx.controller._on_catch(CatchRecord(1.6, True, reel_s=3))
    ctx.controller._on_catch(CatchRecord(1.7, True, reel_s=3))
    assert ctx.controller.running
    assert progress[-1]["streak"] == 2 and progress[-1]["goal"] == 3 and progress[-1]["reels"] == 4
    ctx.controller._on_catch(CatchRecord(2.0, True, reel_s=3))
    assert not ctx.controller.running and ended == [True]
    assert ctx.get("detection.shake_button_color") == "#3E445A"
    assert sorted((r.fish, r.caught) for r in ctx.history.fish_by_rod()) == [("(name not read)", 3), ("Trout", 1)]
    panel = LearningPanel(ctx)
    assert "Calibrated" in panel.status.text() and "Trout" in panel.fish.text()
    assert panel.cells["calm"][1].text() == "1"
    ctx.reset_learning()
    assert ctx.current_tuning() is None
    ctx.shutdown()


def test_calibration_lets_the_fish_on_the_line_finish_before_stopping(home, qapp):
    # Live (Dec 19, Bellona's Waraxe): the last catch of the streak was counted once its name was
    # read, while the next fish was already being reeled, and calibration stopped mid-reel.
    from fisch_macro.core.state import MacroState
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    ctx.set("learning.calibration_streak", 3)
    ctrl = ctx.controller
    ctrl.engine.start = lambda: None
    ctrl.engine.stop = lambda: None
    ctrl.preflight = None
    ctrl.start(calibrate=True)
    for i in range(3):
        ctrl._on_state(MacroState.REELING)
        ctrl._on_catch(CatchRecord(1.0 + i, True, reel_s=3))
    assert ctrl.running                                  # the fish being reeled comes first
    ctrl._on_state(MacroState.REELING)
    assert ctrl.running
    ctrl._on_state(MacroState.CASTING)                   # that fish is done: now it stops
    assert not ctrl.running
    ctrl.start(calibrate=True)                           # between fish it stops at once
    for i in range(3):
        ctrl._on_state(MacroState.WAITING)
        ctrl._on_catch(CatchRecord(5.0 + i, True, reel_s=3))
    assert not ctrl.running
    ctx.shutdown()
