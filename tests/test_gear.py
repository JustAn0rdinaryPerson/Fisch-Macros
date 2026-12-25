"""Gear guide: Enchant finder ranking and the accessory list."""
from __future__ import annotations

import math

from fisch_macro.core import gear, rods


def test_effect_gains_reads_effect_text():
    g = gear.effect_gains("+30% fish weight; 10% chance for Doomed; x2.25 XP from all catches")
    assert g["weight"] == 30
    assert g["mutation"] == 10
    assert math.isclose(g["mut_value"], 10 * (6.0 - 1))      # Doomed sells for 6x (Mutations page)
    assert g["xp_mult"] == 2.25
    flash = gear.effect_gains("25% chance for +100% Progress Speed, otherwise +15%")
    assert "mutation" not in flash                            # a chance for progress, not a mutation


def test_averaged_effects():
    assert math.isclose(gear.enchant_extra("Abyssal")["weight"], 16)      # 80% +30%, 20% -40%
    assert math.isclose(gear.enchant_extra("Flashline")["progress"], 36.25)


def test_lure_speed_stops_at_cap():
    assert gear.lure_factor(120) == gear.lure_factor(99)
    assert gear.cycle_seconds(50, 0) < gear.cycle_seconds(0, 0)
    assert gear.cycle_seconds(0, 100) < gear.cycle_seconds(0, 0)


def test_goals_pick_sensible_enchants():
    xp = gear.rank("Flimsy Rod", gear.goal("xp").weights, include_sovereign=False, top=3)
    assert xp[0].names[0] == "Clever"                         # x2.25 XP is the biggest XP boost
    luck = gear.rank("Flimsy Rod", gear.goal("luck").weights, include_sovereign=False, top=3)
    assert luck[0].names[0] == "Immortal"                     # +75% luck, the most a normal enchant gives
    easy = gear.rank("Flimsy Rod", gear.goal("easy").weights, include_sovereign=False, top=3)
    assert rods.find_enchant(easy[0].names[0]).control > 0
    speed = gear.rank("Flimsy Rod", gear.goal("speed").weights, top=3)
    assert speed[0].gains["speed"] > 30


def test_every_setup_is_legal():
    for s in gear.rank("Flimsy Rod", gear.goal("money").weights, include_limited=True, top=20):
        picked = [rods.find_enchant(n) for n in s.names]
        if picked and picked[0].sovereign:
            assert all(e.slot == "affix" for e in picked[1:])
            assert len({e.pillar for e in picked[1:]}) == len(picked) - 1    # one affix per pillar
        else:
            assert len(picked) <= 2
            assert picked[0].slot in ("primary", "both")
            if len(picked) == 2:
                assert picked[0].slot == "primary" and picked[1].slot == "secondary"


def test_northstar_and_eldritch_are_only_ever_suggested_alone():
    """They fill both enchant slots, so no rod and no goal may pair them with another enchant."""
    for names, _picked in gear.setups("Flimsy Rod", include_limited=True):
        if {"Northstar", "Eldritch"} & set(names):
            assert len(names) == 1, names
    seen = set()
    for rod in ("Flimsy Rod", "Santa's Wishkeeper"):
        for g in gear.GOALS:
            for s in gear.rank(rod, g.weights, include_limited=True, include_sovereign=False, top=10):
                shown = {"Northstar", "Eldritch"} & (set(s.names) | set(s.alts))
                assert not shown or len(s.names) == 1, (rod, g.key, s.title)
                seen |= shown
    assert "Northstar" in seen        # still suggested, on its own, where it is worth it


def test_limited_filter():
    plain = gear.rank("Flimsy Rod", gear.goal("mutations").weights, include_limited=False, top=20)
    assert not any(s.limited for s in plain)


def test_results_are_varied():
    found = gear.rank("Flimsy Rod", gear.goal("money").weights, top=8)
    mains = [s.names[0] for s in found]
    assert all(mains.count(m) <= 2 for m in mains)


def test_evaluate_current_setup():
    w = gear.goal("luck").weights
    best = gear.rank("Flimsy Rod", w, top=1)[0]
    mine = gear.evaluate("Flimsy Rod", ["Hasty"], w)
    assert mine.score < best.score
    assert gear.evaluate("Flimsy Rod", [], w).score == 0


def test_infinite_rod_stats_dont_break_scoring():
    inf_rods = [r for r in rods.rods() if any(math.isinf(getattr(r, k)) for k in rods.STAT_KEYS)]
    for r in inf_rods[:5]:
        for s in gear.rank(r.name, gear.goal("speed").weights, top=3):
            assert math.isfinite(s.score)


def test_accessories_loaded():
    items = gear.accessories()
    assert len(items) >= 55
    names = {a.name for a in items}
    assert {"Calm Gauntlets", "Mariana's Gauntlets", "Basic Diving Gear"} <= names
    calm = next(a for a in items if a.name == "Calm Gauntlets")
    assert gear.fishing_gains(calm) == {"shiny": 3.0, "luck": 25.0}
    assert not next(a for a in items if a.name == "Flippers").helps_fishing
    top = gear.best_accessories(gear.goal("luck").weights)
    assert top and top[0][0].name == "Calm Gauntlets"


def test_gear_pages(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.gear import AccessoriesPage, EnchantFinderPage

    ctx = AppContext()
    ctx.set("general.engine", "demo")
    page = EnchantFinderPage(ctx)
    page.recalc()
    assert page.rows[0].setup is not None
    page.goal_group.button(page.goal_keys.index("xp")).click()
    page.recalc()
    assert page.rows[0].setup.names[0] == "Clever"
    page.sliders["luck"].setValue(20)
    assert page.goal_key() == gear.CUSTOM
    page.use_setup(page.rows[0].setup)
    assert ctx.get("rod.enchant") == page.rows[0].setup.names[0]

    acc = AccessoriesPage(ctx)
    total = acc.table.rowCount()
    acc.fishing.setChecked(True)
    assert 0 < acc.table.rowCount() < total
    acc.search.setText("calm")
    assert acc.table.rowCount() == 1
