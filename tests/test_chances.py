"""Catch chances must match the official wiki's own chance calculator (numbers taken from it, 2026-12-17).

The wiki has stopped updating that calculator, so the app's fish and spots now come from the wiki's current fish
data. The maths is still checked against the calculator, on the data the calculator itself used
(tests/fixtures/catch_chances_wiki_tool.json, the app's data before the refresh)."""
import json
import math
from pathlib import Path

import pytest

from fisch_macro.core import chance, worth
from fisch_macro.core.chance import Conditions

CASES = {
    "ocean": (Conditions(pool="Ocean", rod="Rod Of The Depths", bait="Shark Head", weather="Clear", time="Day",
                         season="Winter"),
              {"Haddock": 0.104867, "Sardine": 0.0841867, "Salmon": 0.082253, "Mullet": 0.0730168,
               "Halibut": 0.0306343}),
    "pond": (Conditions(pool="Moosewood/Freshwater Pond", rod="Fortune Rod", bait="Insect", weather="Rain",
                        time="Night", season="Summer", server_luck=2, enchant="Lucky", abundance="Goldfish"),
             {"Goldfish": 0.499332, "Largemouth Bass": 0.133983, "Trout": 0.129928, "Eel": 0.0709082,
              "Common Crate": 0.0486859, "Whiptail Catfish": 0.044779, "Carp": 0.040026, "Bream": 0.0186084,
              "Pike": 0.00754447, "Enchant Relic": 0.00284755}),
    "volcano": (Conditions(pool="Roslit Bay/Roslit Volcano", rod="Magnet Rod", bait="Magnet", weather="Foggy",
                           time="Day", season="Autumn"),
                {"Volcanic Geode": 0.48832, "Quality Bait Crate": 0.48832, "Basalt": 0.00519468,
                 "Ember Perch": 0.00379278, "Enchant Relic": 0.00284759, "Rock": 0.00279988,
                 "Ember Snapper": 0.00213344, "Magma Tang": 0.00213344, "Pyrogrub": 0.00106672}),
    "leviathan": (Conditions(pool="Cultist Lair/The Sanctum/Leviathan Hunt", rod="No-Life Rod",
                             bait="Luminous Larva", weather="Foggy", time="Night", season="Winter", server_luck=3,
                             admin_event="Leviathan Rampage"),
                  {"Leviathan": 0.332715, "Profane Leviathan": 0.15, "Ozark Cavefish": 0.142639,
                   "Scaly Dragonfish": 0.0974952, "Stoplight Loosejaw": 0.0972916, "Swampfish": 0.0898496,
                   "Cave Loach": 0.0348779, "Spiny Hatchetfish": 0.0320309, "Cave Angel Fish": 0.0182419,
                   "Enchant Relic": 0.00170527}),
    "moby": (Conditions(pool="Whale Migration/Moby", rod="Steady Rod", bait="Squid", weather="Clear", time="Day",
                        season="Summer"),
             {"Sardine": 0.0948862, "Sea Bass": 0.0885409, "Mullet": 0.0843427, "Amberjack": 0.0587937,
              "Mackerel": 0.0585717, "Salmon": 0.0542947, "Yellowfin Tuna": 0.049141, "Cod": 0.0435507,
              "Halibut": 0.0372093, "Barracuda": 0.0371755, "Bluefin Tuna": 0.0279791, "Swordfish": 0.0235146}),
    "ancient": (Conditions(pool="Ancient Isle/Surrounding Ocean", rod="Frog Rod", passive_state="2 Frogs Active",
                           enchant="Storming", weather="Rain", time="Night", season="Spring",
                           limited_events=["Lucky Event"], extra_luck=40, abundance="Cobia"),
                {"Piranha": 0.155916, "Cobia": 0.118438, "Mullet": 0.100336, "Cod": 0.0860436,
                 "Sea Bass": 0.0860436, "Meg's Spine": 0.0496465, "Meg's Fang": 0.0496446,
                 "Anomalocaris": 0.0473518, "Common Crate": 0.0448375, "Bait Crate": 0.0415242,
                 "Ancient Fragment": 0.040871, "Helicoprion": 0.0367322}),
    "aurora": (Conditions(pool="Snowcap Island/Surrounding Ocean", rod="Rod Of The Depths", enchant="Divine",
                          secondary_enchant="Quality", bait="Shark Head", weather="Aurora Borealis", time="Night",
                          season="Winter", fishing_luck_event=True),
               {"Moon Wood": 0.221146, "Ringle": 0.126665, "Glacierfish": 0.117925, "Colossal Squid": 0.117925,
                "Moonfish": 0.089113, "Skipjack Tuna": 0.0626042, "Arctic Char": 0.0563447,
                "Carbon Crate": 0.0520567, "Common Crate": 0.0461609, "Bait Crate": 0.0452653,
                "Fish Barrel": 0.0442911, "Lingcod": 0.0140859}),
    "keepers": (Conditions(pool="Keepers Altar", rod="Rod Of The Depths", weather="Clear", time="Day", season="Spring"),
                {"Bluefish": 0.410254, "Lapisjack": 0.280249, "Pale Tang": 0.207595, "Keepers Guardian": 0.0575829,
                 "Void Wood": 0.0225984, "Umbral Shark": 0.0107381, "Seaweed": 0.0047762}),
    "depth": (Conditions(pool="The Depths/Absolute Darkness", rod="Rod Of The Depths", bait="Shark Head",
                         weather="Clear", time="Night", season="Autumn", server_luck=2),
              {"Deep-sea Dragonfish": 0.166039, "Deep-sea Hatchetfish": 0.166039, "Ancient Depth Serpent": 0.114155,
               "Three-eyed Fish": 0.0853577, "Luminescent Minnow": 0.0531893, "Goblin Shark": 0.0531796,
               "Sea Snake": 0.0505508, "Barreleye Fish": 0.0505489, "Mutated Shark": 0.0422139,
               "Enchant Relic": 0.0419997, "Black Dragon Fish": 0.035408, "Nautilus": 0.0352379}),
}
# The wiki tool's Moby pool only adds up to 80.476%: it counts Moby's own weight in the pool total and then
# replaces Moby's share with 15% of the Blue Whale's. Ours adds up to 100%, so for that case only the fish's
# chances compared with each other (relative to Sardine) must match.
RELATIVE = {"moby": "Sardine"}


@pytest.fixture
def wiki_tool_data(monkeypatch):
    old = json.loads((Path(__file__).parent / "fixtures" / "catch_chances_wiki_tool.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(chance, "data", lambda: old)
    return old


@pytest.mark.parametrize("case", sorted(CASES))
def test_matches_wiki_calculator(case, wiki_tool_data):
    cond, expected = CASES[case]
    got = {r.name: r.chance for r in chance.chances(cond)}
    assert math.isclose(sum(got.values()), 1.0, rel_tol=1e-6)
    for name, want in expected.items():
        ref = RELATIVE.get(case)
        if ref:
            assert got[name] / got[ref] == pytest.approx(want / expected[ref], rel=1e-3), name
            continue
        assert got.get(name, 0) == pytest.approx(want, rel=1e-3, abs=2e-6), name


def test_every_pool_adds_up():
    for p in chance.pools():
        rows = chance.chances(Conditions(pool=p["name"]))
        total = sum(r.chance for r in rows)
        assert total == pytest.approx(1.0, abs=1e-6) or not rows or total == 0, p["name"]


def test_casts_helpers():
    assert chance.within(0.5, 2) == pytest.approx(0.75)
    assert chance.catches_for(0.5, 0.5) == 1
    assert chance.catches_for(0.01, 0.5) == 69
    assert chance.catches_for(0) == math.inf


def test_season_rotates_every_9_6_hours():
    period = 60 * 576
    assert chance.current_season(0) == "Spring"
    assert chance.current_season(period) == "Summer"
    assert chance.current_season(period * 4 + 1) == "Spring"


def test_calculators_page(qapp, home, monkeypatch):
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QImage

    from fisch_macro.core import fishpics
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.calculators import CalculatorsPage, wiki_url

    assert wiki_url("Meg's Fang") == "https://fischipedia.org/wiki/Meg%27s_Fang"
    ctx = AppContext()
    page = CalculatorsPage(ctx)
    v = page.value_panel
    v.fish.setCurrentIndex(v.fish.findData("Cod"))
    v.fish_changed()
    cod = worth.find_fish("Cod")
    v.kg.setValue(cod.base_kg * 2)
    assert v.value.text() == worth.money(worth.value(cod, cod.base_kg * 2))
    v.attrs["Glitched"][0].setChecked(True)
    assert v.value.text() == "C$0"
    c = page.chance_panel
    assert c.current_pool() == "Ocean"
    assert c.table.rowCount() > 10
    c.enchant2.setCurrentIndex(c.enchant2.findData("Peppermint"))
    c.enchant.setCurrentIndex(c.enchant.findData("Northstar"))       # fills both enchant slots
    assert c.conditions().secondary_enchant == "" and not c.enchant2.isEnabled()
    c.enchant.setCurrentIndex(0)
    assert c.conditions().secondary_enchant == "Peppermint" and c.enchant2.isEnabled()
    c.enchant2.setCurrentIndex(0)
    assert c.table.horizontalHeaderItem(4).text() == "Weather"
    shown = []
    monkeypatch.setattr(fishpics, "fetch_async", lambda image, done: shown.append(image))
    c.table.selectRow(0)
    assert "per catch" in c.target_name.text()
    first = c.table.item(0, 0).text()
    assert shown and shown[-1] == chance.fish_info(first)["image"]
    assert "Bait:" in c.target_prefs.text() and "Season:" in c.target_prefs.text()
    png = QBuffer()
    png.open(QBuffer.WriteOnly)
    img = QImage(4, 4, QImage.Format_RGB32)
    img.fill(0x3366AA)
    img.save(png, "PNG")
    c._picture_arrived(shown[-1], bytes(png.data()), "")
    assert not c.picture.pixmap().isNull()
    c._picture_arrived("Someone else.png", None, "nope")      # a late answer for another fish is ignored
    assert not c.picture.pixmap().isNull()
    # Holiday and past-event spots are left out of the location list.
    assert not any(chance.is_holiday(n) and not chance.event_on(n) for n in c.pool_items)
    assert "Lucky Event/Rowdy McCharm" not in c.pool_items
    c.select_pool("Cultist Lair/The Sanctum/Leviathan Hunt")
    assert c.current_pool() == "Cultist Lair/The Sanctum/Leviathan Hunt"
    # Searching a fish shows only the spots it bites in, and its row.
    c.search.setText("Goldfish")
    shown = [n for n, it in c.pool_items.items() if not it.isHidden()]
    assert shown and all(any("goldfish" in f.casefold() for f in chance.pool(n)["fish"])
                         or any(o.startswith(n + "/") for o in shown) for n in shown)   # or a spot inside it
    assert "found in" in c.found.text()
    assert all("goldfish" in c.table.item(i, 0).text().casefold() for i in range(c.table.rowCount()))
    assert c.conditions().holiday_fish is False
    c.search.setText("Confetti Carp")
    assert c.table.rowCount() == 0
    c.search.setText("")
    assert all(not it.isHidden() for it in c.pool_items.values())


def test_no_past_events_offered():
    assert chance.running_events(time_of("2026-12-10")) == []
    assert chance.running_events(time_of("2026-12-17")) == ["Fischmas 3"]
    assert chance.running_events(time_of("2027-01-20")) == []
    assert chance.running_events(time_of("2025-10-20")) == ["FischFright 2025"]


def time_of(day: str) -> float:
    from datetime import datetime, timezone
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()


def test_aquarium_matches_wiki():
    """Numbers from the wiki's own Personal Aquarium Calculator code (calculateEarnings), 2026-12-17."""
    from fisch_macro.core import aquarium
    gws, cod, meg = (worth.find_fish(n) for n in ("Great White Shark", "Cod", "Megalodon"))
    assert aquarium.earnings(gws, 1850.5, "Albino", 1, ["Fish Chow"], shiny=True, alpha=True) == 11327
    assert aquarium.earnings(cod, 5) == 14
    assert aquarium.earnings(meg, 60000, "Celestial", 2, ["Guppies' Best", "Splash Snacks"], sparkling=True) == 18420
    assert aquarium.earnings(meg, meg.base_kg * 0.5, "Celestial", shiny=True, sparkling=True) == 21850
    assert aquarium.earnings(meg, meg.base_kg * 3, "Celestial") == 30230
    assert aquarium.earnings(meg, meg.base_kg, glitched=True) == 0
    assert aquarium.earnings(meg, meg.base_kg, "Putrid") == 0
    assert aquarium.xp_per_hour(meg) == 3000
    rewards = aquarium.rewards("Exotic")
    assert sum(r.chance for r in rewards) == pytest.approx(1)
    assert sum(r.per_hour for r in rewards) == pytest.approx(12 * 7)
    best = aquarium.best_fish(limit=5)
    assert len(best) == 5 and best[0][2] >= best[-1][2]


def test_xp_to_level_matches_wiki():
    from fisch_macro.core import levels
    assert levels.xp_between(1, 2) == 190
    assert levels.xp_between(1, 100) == 940500
    assert levels.xp_between(999, 1001) == 569810
    assert levels.xp_between(1, 2000) == 997120000
    assert levels.xp_between(5, 5) == 0
    assert levels.xp_between(1, 5000) == levels.xp_between(1, 2000)


def test_aquarium_and_level_tabs(qapp, home):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.calculators import CalculatorsPage

    page = CalculatorsPage(AppContext())
    a = page.aquarium_panel
    a.fish.setCurrentIndex(a.fish.findData("Megalodon"))
    a.fish_changed()
    assert "C$" in a.online.text() and a.items.rowCount() > 10 and a.best.rowCount() == 10
    a.skip["Exotic"].setChecked(True)
    assert all(a.best.item(i, 2).text() != "Exotic" for i in range(a.best.rowCount()))
    lv = page.level_panel
    lv.end.setValue(100)
    assert lv.result.text() == "940,500 XP"


def test_wiki_refresh_has_the_new_fish_and_spots():
    fish = chance.data()["fish"]
    assert len(fish) >= 1700
    for name in ("Megamouth Shark", "Forbidden Plesiosaur", "Skolopendra", "Abyssacuda"):
        assert name in fish, name
    names = {p["name"] for p in chance.pools()}
    for spot in ("Skycrest", "Drylands/Claypans", "Kraken Lair", "The Deep/Lower Deep", "Toxic Grove"):
        assert spot in names, spot
    # Old spot names that the wiki has renamed are gone, and their hunt flags carried over.
    assert "Atlantis/Kraken Hunt" not in names
    assert chance.pool("Kraken Lair/Kraken Hunt")["hunt_fish"] == ["The Kraken"]
    # Every fish knows its picture and its likes.
    cod = chance.fish_info("Cod")
    assert cod["image"] == "Cod.png" and cod["bait"] == ["Minnow"] and "Foggy" in cod["weather"]
    assert "Ocean" in chance.spots_of("Cod")
    # This year's Fischgiving turkeys are event catches: they stay out of everyday spots.
    assert "Dino Turkey" not in chance.pool("Ancient Isle/Surrounding Ocean")["fish"]


def test_set_chance_catches_take_their_share_first():
    spot = next(p["name"] for p in chance.everyday_pools() if "Forbidden Plesiosaur" in p["fish"])
    got = {r.name: r.chance for r in chance.chances(Conditions(pool=spot))}
    assert got["Forbidden Plesiosaur"] == pytest.approx(1 / 500_000, rel=0.02)   # after relics' fixed share
    assert sum(got.values()) == pytest.approx(1.0)


def test_picture_addresses_follow_the_wiki():
    from fisch_macro.core import fishpics
    # Checked against the wiki's own image info (2026-12-17).
    assert fishpics.urls("Manta Ray.png")[0] == \
        "https://static.wikitide.net/fischwiki/thumb/e/e6/Manta_Ray.png/160px-Manta_Ray.png"
    assert fishpics.urls("Sea Pickle.png")[1] == "https://static.wikitide.net/fischwiki/f/ff/Sea_Pickle.png"
    assert "Meg%27s_Fang.png" in fishpics.urls("Meg's Fang.png")[0]
    assert fishpics.urls("../evil.png") == [] and fishpics.urls("a/b.png") == []


def test_pictures_only_from_the_wiki_image_server(home, monkeypatch):
    from fisch_macro.core import fishpics
    for bad in ("http://static.wikitide.net/x.png", "https://evil.example/x.png",
                "https://static.wikitide.net:8443/x.png", "https://user@static.wikitide.net/x.png"):
        with pytest.raises(fishpics.PictureError):
            fishpics.check_url(bad)
    assert fishpics.is_picture(b"\x89PNG\r\n\x1a\n....")
    assert not fishpics.is_picture(b"<html>not a picture</html>")
    calls = []

    def fake(url):
        calls.append(url)
        if "thumb" in url:
            raise fishpics.PictureError("no thumbnail")
        return b"\x89PNG\r\n\x1a\nfake"
    monkeypatch.setattr(fishpics, "download", fake)
    assert fishpics.get("Cod.png").startswith(b"\x89PNG")
    assert len(calls) == 2                       # thumbnail failed, the full picture worked
    assert fishpics.cached("Cod.png").parent == home / "fish_pictures" or fishpics.cached("Cod.png").exists()
    fishpics.get("Cod.png")
    assert len(calls) == 2                       # second time: from this PC, no download
    monkeypatch.setattr(fishpics, "download", lambda url: (_ for _ in ()).throw(fishpics.PictureError("x")))
    with pytest.raises(fishpics.PictureError):
        fishpics.get("Haddock.png")


def test_fischmas_3_spot_and_admin_events_show_only_while_it_runs():
    during, after = time_of("2026-12-23"), time_of("2027-02-01")
    names = lambda now: {p["name"] for p in chance.everyday_pools(now)}
    assert "Fischmas 3" in names(during) and "Fischmas 3" not in names(after)
    assert "Fischmas Miracle" in chance.everyday_admin_events(during)
    assert "Fischmas Miracle" not in chance.everyday_admin_events(after)
    assert not any("fischfright" in n.casefold() for n in names(during))
    assert "Fischmas 3" not in chance.event_switches(during)      # it only has its own spot: nothing to switch
    got = {f.name: f.chance for f in chance.chances(Conditions(pool="Fischmas 3", rod="Fallen Divinity",
                                                               bait="Gingerbread Grub", weather="Clear", time="Day",
                                                               season="Winter", holiday_fish=False))}
    assert got["Sugar Cookie"] > got["Santa Walrus"] > 0 and abs(sum(got.values()) - 1) < 1e-6


def test_past_event_fish_are_not_offered():
    skycrest = chance.pool("Skycrest")["fish"]
    assert skycrest and "Banana Eel" not in skycrest               # a Fischfest 2 fish
    assert "Furred Trout" in chance.pool("Frozen Furnace")["fish"]


def test_new_fish_and_mutations_have_a_price():
    p = worth.price("Black Ice Furred Trout", 5)
    assert p.fish.name == "Furred Trout" and p.mutations == ["Black Ice"] and p.value == 60000
    assert worth.price("Dry Ice", 0.5).fish.name == "Dry Ice"        # the item, not only the mutation
