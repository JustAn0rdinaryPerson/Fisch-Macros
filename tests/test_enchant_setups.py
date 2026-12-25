"""Sovereign enchants, affixes, and the combined stats (with the bar size) that calibration uses."""
import math

import pytest

from fisch_macro.core import reellook, rods, tuning


def test_every_enchant_has_one_slot_and_affixes_one_pillar():
    for e in rods.enchants():
        assert e.slot in ("primary", "secondary", "both", "sovereign", "affix"), e.name
        assert (e.pillar in rods.PILLARS) == (e.slot == "affix"), e.name
    assert {e.name for e in rods.enchants("sovereign")} == {
        "Steady Crown", "Glimmering Crown", "Stonewake Crown", "Immortal Might", "Magnitude Might",
        "Swift Might", "Menacing Spirit", "Starforged Spirit", "Propensity Spirit",
        "Sub-Zero"}
    assert {e.name for e in rods.affixes("twisted")} == {"Twisted", "Crested (affix)"}
    assert {e.name for e in rods.affixes("quest")} == {"Sanctified", "Sifting", "Unshakeable"}
    assert "Spooky (affix)" in {e.name for e in rods.affixes("limited")}
    # Sovereign enchants are picked in the main slot; affixes never show up in the normal slots.
    main = {e.name for e in rods.main_enchants()}
    assert "Steady Crown" in main and "Controlled" in main
    assert not {e.name for e in rods.enchants("affix")} & (main | {e.name for e in rods.enchants("secondary")})


def test_sovereign_with_three_affixes_adds_everything():
    base = rods.find_rod("Steady Rod")
    c = rods.combine("Steady Rod", "Steady Crown", "", 0, ["Twisted", "Sanctified", "Spooky (affix)"])
    assert c.keeperbound and [e.name for e in c.enchants] == ["Steady Crown", "Twisted", "Sanctified",
                                                                 "Spooky (affix)"]
    assert c.control == round(base.control + 0.1 - 0.1 + 0.05, 3)
    assert c.progress_speed == base.progress_speed + 25 + 30 + 10
    assert c.resilience == base.resilience + 25
    assert c.bar == pytest.approx(rods.BASE_BAR + c.control)


def test_sovereign_switches_the_secondary_off_and_affixes_need_a_sovereign():
    c = rods.combine("Rapid Rod", "Swift Might", "Overclocked", 0, ["Twisted"])
    assert [e.name for e in c.enchants] == ["Swift Might", "Twisted"]
    assert any("Overclocked is switched off" in n for n in c.notes)
    normal = rods.combine("Rapid Rod", "Hasty", "Overclocked", 0, ["Twisted", "Sanctified", ""])
    assert [e.name for e in normal.enchants] == ["Hasty", "Overclocked"]
    assert any("Affixes only work" in n for n in normal.notes)


def test_northstar_and_eldritch_fill_both_slots():
    for name in ("Northstar", "Eldritch"):
        c = rods.combine("Rapid Rod", name, "Overclocked")
        assert [e.name for e in c.enchants] == [name] and not c.keeperbound
        assert any("Overclocked is switched off" in n for n in c.notes)
        # Settings saved while the app still offered it as a secondary enchant.
        assert [e.name for e in rods.combine("Rapid Rod", "", name).enchants] == [name]
        old = rods.combine("Rapid Rod", "Hasty", name)
        assert [e.name for e in old.enchants] == ["Hasty"]
        assert any("pick it as the main enchant" in n for n in old.notes)


def test_hand_edited_settings_cant_build_impossible_setups():
    # Two affixes from one pillar, an affix in the main slot, a primary enchant as secondary.
    c = rods.combine("Rapid Rod", "Steady Crown", "", 0, ["Twisted", "Crested (affix)", ""])
    assert [e.name for e in c.enchants] == ["Steady Crown", "Twisted"]
    assert rods.combine("Rapid Rod", "Twisted").enchants == []
    assert [e.name for e in rods.combine("Rapid Rod", "", "Hasty").enchants] == []


def test_every_valid_setup_combines():
    """Every main enchant with every secondary, and every Sovereign enchant with every affix mix."""
    rod = "Steady Rod"
    seconds = [""] + [e.name for e in rods.enchants("secondary")]
    for m in [""] + [e.name for e in rods.enchants("primary")]:
        both = bool(m) and rods.find_enchant(m).fills_both
        for s in seconds:
            c = rods.combine(rod, m, s)
            assert not c.keeperbound and len(c.enchants) == bool(m) + (bool(s) and not both)
    pillars = [[""] + [e.name for e in rods.affixes(p)] for p in rods.PILLARS]
    for sov in rods.enchants("sovereign"):
        for a in pillars[0]:
            for b in pillars[1]:
                for d in pillars[2]:
                    c = rods.combine(rod, sov.name, "", 0, [a, b, d])
                    assert c.keeperbound and len(c.enchants) == 1 + bool(a) + bool(b) + bool(d)
                    assert not math.isnan(c.control) and 0.05 <= c.bar <= 1.0


def test_profile_helpers_and_learning_key():
    normal = {"name": "Rapid Rod", "enchant": "Hasty", "secondary_enchant": "Overclocked"}
    assert tuning.combo_key({"rod": normal}) == "Rapid Rod | Hasty | Overclocked"   # unchanged from before
    keeper = {"name": "Rapid Rod", "enchant": "Steady Crown", "secondary_enchant": "Overclocked",
              "affix_twisted": "Twisted", "affix_quest": "", "affix_limited": "Spooky (affix)"}
    assert tuning.combo_key({"rod": keeper}) == "Rapid Rod | Steady Crown | - | Twisted | Spooky (affix)"
    assert rods.enchant_names(keeper) == ["Steady Crown", "Twisted", "Spooky (affix)"]
    assert rods.combine_profile(keeper).control == rods.combine("Rapid Rod", "Steady Crown", "", 0,
                                                                ["Twisted", "", "Spooky (affix)"]).control


def test_wiki_refresh():
    oni = rods.find_rod("Onirifalx")
    assert oni.resilience == -math.inf and oni.progress_speed == 70
    c = rods.combine("Onirifalx", "Resilient")
    assert c.resilience == -math.inf and any("resilience enchants" in n for n in c.notes)
    assert rods.suggest(c).values["reel.sensitivity"] > 0
    w = rods.find_rod("Santa's Wishkeeper")
    assert (w.lure_speed, w.luck, w.control, w.resilience, w.max_kg) == (125, 255, 0.2, 25, None)
    assert rods.combine("Flimsy Rod", "Steady Crown", "", 0, ["", "Unshakeable", ""]).max_kg is None


def test_stats_width_keeps_a_small_peak_and_breaks_ties():
    # 70 readings at 50% and 15 at 30%: without a reference the small peak is dropped as misreads.
    widths = [0.5] * 70 + [0.3] * 15
    assert reellook._width_modes(widths) == [0.5]
    assert reellook._width_modes(widths, expected=0.3) == [0.5, 0.3]
    look = reellook.ReelLook(track=[572, 900, 1348, 932], widths=[0.5], expected=0.3)
    assert look.matches_stats is False and "stats say 30%" in look.summary()
    look.widths = [0.5, 0.31]
    assert look.matches_stats is True
    back = reellook.ReelLook.from_json(dict(look.to_json(), bar={"bins": []}))
    assert back is not None and back.expected == pytest.approx(0.3)


def test_stats_width_picks_between_disagreeing_readers():
    import numpy as np
    from fisch_macro.core.vision import Track
    track = Track(0, 30, 0, 800, False)
    imgs = [np.zeros((4, 4, 3), np.uint8) for _ in range(20)]       # the same frames, read two ways
    general = [reellook.Frame(i, track=track, bar=(100, 340)) for i in imgs]   # 30% of the track
    shape = [reellook.Frame(i, track=track, bar=(100, 500)) for i in imgs]     # 50%
    assert reellook._pick_labels(general, shape, 1.0, expected=0.5) is shape
    assert reellook._pick_labels(general, shape, 1.0, expected=0.3) is general


def test_presets_keep_and_match_affixes():
    import json as _json
    from fisch_macro.core import presets
    from fisch_macro.core.tuning import RodState
    keeper = {"name": "Steady Rod", "enchant": "Steady Crown", "affix_twisted": "Twisted", "affix_quest": "",
              "affix_limited": "Spooky (affix)"}
    st = RodState("k")
    st.look = {"version": reellook.VERSION}
    d = presets.export(st, keeper)
    assert d["affixes"] == ["Twisted", "", "Spooky (affix)"]
    assert presets._affixes(d["affixes"]) == ("Twisted", "", "Spooky (affix)")
    assert presets._affixes(None) == ("", "", "") and presets._affixes("x") == ("", "", "")
    p = presets.Preset(rod="Steady Rod", enchant="Steady Crown", affixes=("Twisted", "", "Spooky (affix)"))
    other = presets.Preset(rod="Steady Rod", enchant="Steady Crown")
    assert presets.find(keeper, [other, p]) is p
    assert presets.find(dict(keeper, affix_twisted="", affix_limited=""), [p, other]) is other
    assert "Spooky (affix)" in p.label
    _json.dumps(d)
