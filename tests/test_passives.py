"""Rod passives in the numbers: the data itself, enchants on rods that change them, and the calculators."""
from __future__ import annotations

import math

import pytest

from fisch_macro.core import chance, gear, passives, rods, worth

WISH = "Santa's Wishkeeper"

# Rods whose wiki page has no Ability box.
NO_PASSIVE = {
    "Carbon Rod", "Experimental Rod", "Fast Rod", "Fischer's Rod", "Fischmas Rod", "Flimsy Rod", "Fortune Rod",
    "Frost Warden Rod", "Frostfire Rod", "Long Rod", "Lucky Rod", "North-Star Rod", "Plastic Rod", "Rapid Rod",
    "Reinforced Rod", "Relic Rod", "Stone Hammer", "Superstar Rod", "Training Rod",
}


def test_every_rod_is_listed_and_every_effect_is_understood():
    known = {n.casefold() for n, _m in worth.mutations("mutation")}
    enchants = {e.name for e in rods.enchants()}
    for r in rods.rods():
        found = passives.states(r.name)
        assert bool(found) != (r.name in NO_PASSIVE), r.name
        assert any(s.mode for s in found) or sum(1 for s in found if not s.name) <= 1, r.name
        for s in found:
            assert 0 <= s.share <= 1
            for m in s.parsed.muts:
                assert m.casefold() in known, (r.name, m)
            assert not s.enchant or s.enchant in enchants
        assert passives.describe(r.name, r.progress_speed)
        for _label, state in passives.choices(r.name) or [("", "")]:
            o = gear.bare(r.name, state=state)
            assert all(math.isfinite(v) for v in (o.seconds, o.weight, o.mut_value, o.xp, o.fish, o.shiny)), r.name
            assert 0 <= o.mutated <= 100.0001


def test_unknown_effects_are_refused():
    with pytest.raises(ValueError):
        passives.parse_effects(("wieght=20",))


def test_fischmas_enchants_are_half_again_as_strong_on_the_wishkeeper():
    merry = rods.combine(WISH, "Merry", "Peppermint")
    assert merry.progress_speed == 10 + 35 * 1.5
    assert merry.lure_speed == 125 + 35 * 1.5
    assert merry.luck == 255 + 25 * 1.5
    assert any("50% stronger" in n for n in merry.notes)
    assert rods.combine(WISH, "Hasty").lure_speed == 125 + 55              # not a Fischmas enchant
    assert rods.combine("Rapid Rod", "Merry").progress_speed == rods.find_rod("Rapid Rod").progress_speed + 35
    affix = rods.combine(WISH, "Steady Crown", "", 0, ["", "", "Festive"])
    assert affix.luck == 255 + 10 * 1.5

    w = gear.goal("money").weights
    holiday = gear.evaluate(WISH, ["Holiday"], w)
    bare = gear.bare(WISH)
    assert math.isclose(holiday.outcome.weight / bare.weight, 1.6)         # +40% fish weight, x1.5
    assert math.isclose(holiday.outcome.mutated - bare.mutated, 30)        # 20% chance of a mutation, x1.5
    assert math.isclose(gear.evaluate("Flimsy Rod", ["Holiday"], w).outcome.weight, 1.4)


def test_wishkeeper_ranks_fischmas_relics_higher():
    w = gear.goal("big").weights

    def lead(rod):
        return gear.evaluate(rod, ["Holiday"], w).score / gear.evaluate(rod, ["Greed"], w).score

    assert lead(WISH) > lead("Flimsy Rod")


def test_a_fish_has_one_mutation():
    values = {"Dry Ice": 10, "Merry": 5, "Darkened": 1.5}
    got = passives.share_out({"Dry Ice": 70, "Merry": 50, "Darkened": 40}, values.get, lambda n: 0)
    assert got == {"Dry Ice": 70, "Merry": 30}
    first = passives.share_out({"Dry Ice": 70, "Darkened": 40}, values.get, lambda n: 2 if n == "Darkened" else 0)
    assert first == {"Darkened": 40, "Dry Ice": 60}
    # Tryhard Rod already makes every fish Tryhard (x10), so Santa's mutations add nothing there.
    s = gear.evaluate("Tryhard Rod", ["Santa"], gear.goal("mutations").weights)
    assert s.gains["mutation"] == 0 and s.gains["mut_value"] == 0


def test_rules_that_change_enchants():
    aria = rods.find_rod("Pinion's Aria")
    assert math.isclose(rods.combine(aria.name, "Controlled").control, aria.control + 0.075, abs_tol=0.001)
    assert rods.combine("Marrow Rod", "Herculean", "").control <= 0.4
    assert rods.combine("Cinder Block Rod", "Fractured").progress_speed == -85
    nevermoor = rods.find_rod("Nevermoor")
    assert rods.combine("Nevermoor", "Sub-Zero").luck == round(nevermoor.luck * 1.2, 2)
    cold = gear.evaluate("Nevermoor", ["Sub-Zero"], gear.goal("money").weights).outcome
    assert math.isclose(cold.weight, (1 + (75 + 32) / 100) * 1.2)          # its own numbers, not the enchant's too
    assert math.isclose(cold.mutated, 100)


def test_states():
    assert [t for t, _s in passives.choices("Fallen Divinity")] == ["Devil's Temptation", "Angel's Blessing"]
    assert passives.choices("Flimsy Rod") == []
    day, night = gear.bare("Wingkeeper", state="Day"), gear.bare("Wingkeeper", state="Night")
    rod = rods.find_rod("Wingkeeper")
    assert day.luck == rod.luck * 2 and night.luck == rod.luck
    assert night.luck < gear.bare("Wingkeeper").luck < day.luck
    assert gear.bare("Buddy Bond Rod").luck == rods.find_rod("Buddy Bond Rod").luck       # not without a friend


def test_catch_chance_counts_passives():
    def calc(**kw):
        return chance.Calculator(chance.Conditions(**kw))

    plain, day = calc(rod="Wingkeeper", time="Night"), calc(rod="Wingkeeper", time="Day")
    assert day.rod_boost["luck_multiply"] == 1 and not plain.rod_boost
    assert calc(rod="Wind Elemental").base_luck() == rods.find_rod("Wind Elemental").luck + 45
    assert calc(rod=WISH, secondary_enchant="Peppermint").base_luck() == 255 + 37.5
    assert "Locked In" in chance.passive_states("Record Breaker")
    rock = {r.name: r.chance for r in chance.chances(chance.Conditions(pool="Ocean", rod="Dave Rod"))}
    assert rock["Rock"] > 0.99

    # Double Secret fish on the Crew Rod: the same weight twice over, with everything else equal.
    fish = next(n for n, f in chance.data()["fish"].items() if f["rarity"] == "Secret" and f["base_chance"] > 0.1
                and not f.get("pool_chance"))
    crew = calc(rod="Crew Rod")
    without = calc(rod="Crew Rod")
    without.rod = {k: v for k, v in crew.rod.items() if k != "x"}
    assert math.isclose(crew.weight(fish, [fish])[0], 2 * without.weight(fish, [fish])[0])


def test_pages_show_the_passive(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.fishing import RodPanel
    from fisch_macro.ui.pages.gear import EnchantFinderPage
    from fisch_macro.ui.pages.progress import RodsProgressPage

    ctx = AppContext()
    ctx.set("general.engine", "demo")
    ctx.set("rod.name", WISH)
    page = EnchantFinderPage(ctx)
    assert "50% stronger" in page.passive_info.text()
    assert page.passive.count() == 2 and page.passive_state() == ""
    average = page.rows[0].setup.outcome.weight
    page.passive.setCurrentIndex(1)
    page.recalc()
    assert page.passive_state() == "Landing 7 presents" and page.rows[0].setup.outcome.weight != average
    page.rod.setCurrentIndex(page.rod.findData("Flimsy Rod"))
    page.recalc()
    assert page.passive.isHidden() and "no passive" in page.passive_info.text()

    assert "50% stronger" in RodPanel(ctx).notes.text()
    assert "50% stronger" in "\n".join(RodsProgressPage(ctx).details(WISH, "Limited")[1])
