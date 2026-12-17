"""Rod presets: export with nothing personal, strict loading, bundled presets and the quick check."""
import json

import pytest

from fisch_macro.core import presets, reellook
from fisch_macro.core.tuning import FishLog, LearningStore, RodState, combo_key
from tests.reelbench import STYLES, simulate

ROD = {"name": "Steady Rod", "enchant": "Clever", "secondary_enchant": ""}


@pytest.fixture(scope="module")
def look():
    style = {s.name: s for s in STYLES}["white_red"]
    frames = []
    for seed in (0, 1, 2):
        for img, _box, _fish in simulate(style, "water", 40, seed):
            f = reellook.label(img, (0, 0), 1.0)
            f.reel = seed
            frames.append(f)
    lk = reellook.learn(frames, 1.0, screen_h=1080)
    assert lk is not None and lk.ready
    lk.updated_at, lk.reels = 1765000000.0, 7
    return lk


def _calibrated(look) -> RodState:
    st = RodState("Steady Rod | Clever | -")
    st.look = look.to_json()
    st.reel["fast"].sens_factor = 1.4
    st.cast.pause_s = 0.09
    st.push, st.fall, st.bar_frac = 2.0, 1.5, 0.3
    st.colors = {"detection.fish_color": "#454958"}
    st.fish["Secret Fish"] = FishLog(caught=5)
    st.calibrated_at = st.updated_at = 1765000000.0
    return st


def test_export_round_trips_and_holds_nothing_personal(look, tmp_path):
    data = presets.export(_calibrated(look), ROD)
    text = json.dumps(data)
    for personal in ("Secret Fish", "1765000000", "Main", "profile", "calibrated_at", "path"):
        assert personal not in text
    assert set(data) == {"format", "version", "rod", "enchant", "secondary_enchant", "affixes", "look", "reel", "cast",
                         "push", "fall", "bar_frac", "bar_colors", "colors"}
    presets.save(data, tmp_path / "p.json")
    p = presets.load(tmp_path / "p.json")
    assert p.rod == "Steady Rod" and p.enchant == "Clever" and p.label == "Steady Rod + Clever"
    assert reellook.ReelLook.from_json(p.state.look).ready
    assert p.state.reel["fast"].sens_factor == pytest.approx(1.4)
    assert p.state.cast.pause_s == pytest.approx(0.09)
    assert p.state.colors == {"detection.fish_color": "#454958"}


def test_uncalibrated_rod_cannot_be_exported():
    with pytest.raises(presets.PresetError):
        presets.export(RodState("x"), ROD)


@pytest.mark.parametrize("text", [
    "not json", "[]", json.dumps({"format": "other"}),
    json.dumps({"format": presets.FORMAT, "version": 99, "rod": "x"}),
    json.dumps({"format": presets.FORMAT, "version": presets.VERSION, "rod": "", "look": {}}),
    json.dumps({"format": presets.FORMAT, "version": presets.VERSION, "rod": "x", "look": {"track": "oops"}}),
    "x" * (presets.MAX_BYTES + 1),
])
def test_bad_files_are_refused_with_a_reason(text):
    with pytest.raises(presets.PresetError) as err:
        presets.parse(text)
    assert str(err.value)


def test_untrusted_values_are_checked_and_extras_dropped(look):
    data = presets.export(_calibrated(look), ROD)
    data["reel"]["calm"]["sens_factor"] = 1e9            # clamped
    data["cast"]["pause_s"] = "abc"
    data["colors"]["detection.fish_color"] = "javascript:"
    data["colors"]["general.engine"] = "#000000"           # presets can't change other settings
    data["fish"] = {"x": {"caught": 1}}
    data["rod"] = "R" * 500
    p = presets.parse(json.dumps(data))
    assert p.state.reel["calm"].sens_factor == 2.0
    assert p.state.cast.pause_s == pytest.approx(0.07)
    assert p.state.colors == {} and p.state.fish == {}
    assert len(p.rod) == presets.NAME_MAX


def test_bundled_preset_seeds_a_new_rod_and_needs_a_quick_check(look, tmp_path, monkeypatch):
    folder = tmp_path / "presets"
    folder.mkdir()
    presets.save(presets.export(_calibrated(look), ROD), folder / "steady.json")
    (folder / "broken.json").write_text("{", encoding="utf-8")
    monkeypatch.setattr(presets, "presets_dir", lambda: folder)
    assert [p.rod for p in presets.bundled()] == ["Steady Rod"]
    assert presets.find({"name": "steady rod"}).rod == "Steady Rod"    # same rod, other enchant still fits
    assert presets.find({"name": "Other Rod"}) is None

    store = LearningStore(tmp_path / "learned.json")
    key = combo_key({"rod": ROD})
    assert presets.seed(store, "Main", key, ROD) is not None
    st = store.peek("Main", key)
    assert st.look and presets.needs_check(st) and st.preset["source"] == "bundled"
    assert presets.seed(store, "Main", key, ROD) is None          # never twice, never over learned values
    store.save()
    again = LearningStore(tmp_path / "learned.json").peek("Main", key)
    assert presets.needs_check(again)
    presets.mark_checked(again)
    assert not presets.needs_check(again)


def test_quick_check_goal(look, tmp_path, monkeypatch, qapp):
    from fisch_macro.core.engine import SessionController
    from fisch_macro.core.tuning import RodTuner

    store = LearningStore(tmp_path / "learned.json")
    profile = {"rod": ROD, "learning": {"calibration_streak": 10, "preset_check_streak": 3}}
    p = presets.parse(json.dumps(presets.export(_calibrated(look), ROD)))
    presets.apply(store.state("Main", combo_key(profile)), p)

    class Ctl:
        profile = {}
        _full_calibration = False
        preset_check = SessionController.preset_check
        _calibration_target = SessionController._calibration_target
    ctl = Ctl()
    ctl.profile = profile
    ctl.tuner = RodTuner(store, "Main", profile, calibrating=True)
    assert ctl._calibration_target() == 3
    ctl._full_calibration = True
    assert ctl._calibration_target() == 10
    ctl._full_calibration = False
    presets.mark_checked(ctl.tuner.state)
    assert ctl._calibration_target() == 10


def test_app_exports_and_loads_presets(home, qapp, look, tmp_path):
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    ctx.set("rod.name", "Steady Rod")
    with pytest.raises(presets.PresetError):
        ctx.export_preset(tmp_path / "none.json")
    p = presets.parse(json.dumps(presets.export(_calibrated(look), ROD)), source="file")
    ctx.import_preset(p)
    assert ctx.rod_calibrated() and ctx.preset_check_pending()
    st = ctx.current_tuning()
    presets.mark_checked(st)
    ctx.export_preset(tmp_path / "out.json")
    assert presets.load(tmp_path / "out.json").rod == "Steady Rod"


def test_a_finished_calibration_counts_without_a_reel_look(home, qapp):
    """With a fast lure the fish can come in without a reel to learn from: the rod still counts as
    calibrated once a calibration finished, until what was learned is reset."""
    from fisch_macro.core.tuning import RodTuner
    from fisch_macro.ui.context import AppContext
    ctx = AppContext()
    ctx.set("rod.name", "Steady Rod")
    assert not ctx.rod_calibrated()
    tuner = RodTuner(ctx.learning, ctx.store.active_profile, ctx.store.profile_values(), calibrating=True)
    ctx._calibration_ended(tuner, True)
    assert not ctx.current_tuning().look and ctx.rod_calibrated()
    ctx.reset_learning()
    assert not ctx.rod_calibrated()
