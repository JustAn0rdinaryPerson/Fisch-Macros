"""Rod interactions: what a rod itself does on the reel is named by its kind and never a boss's attack."""
import logging

import pytest

from fisch_macro.core import bosses, interactions, rods
from test_bosses import feed, steady


def watcher(rod, **kw):
    return bosses.BossWatcher(interactions=interactions.for_rod(rod), **kw)


def shrunk(p0, seconds=1.0):
    n = int(seconds * 60)
    return [(p0, 0.5, 0.44, 0.56, i % 2 == 0) for i in range(n)]


def test_every_rod_in_the_list_is_a_real_rod_and_says_what_it_does():
    names = {r.name for r in rods.rods()}
    for rod, items in interactions.catalog().items():
        assert items and rod in names, rod
        for i in items:
            assert i.kind and i.does.endswith("."), (rod, i)
            assert set(i.causes) <= set(bosses.KINDS)
            assert all(0 < x <= 1 for x in i.gain + i.lose)


@pytest.mark.parametrize("rod, kind", [
    ("Chasm-Stalker", "whirlpool"), ("Trident Rod", "slash"), ("Olympian Godbreaker", "black hole"),
    ("Black Fairy", "knife minigame"), ("Doomsekkar Rod", "bombs")])
def test_a_rods_interactions_have_their_kind(rod, kind):
    assert kind in [i.kind for i in interactions.for_rod(rod)]


def test_a_rod_without_interactions_has_none():
    assert interactions.for_rod("Flimsy Rod") == () and interactions.for_rod("") == ()


def test_the_whirlpool_shrinking_the_bar_on_a_slow_fish_is_not_a_boss(caplog):
    w = watcher("Chasm-Stalker")
    t = feed(w, steady(150, 0.3))                       # filling at a boss's speed: a slow fish
    with caplog.at_level(logging.INFO, bosses.log.name):
        t = feed(w, shrunk(0.34), start=t)
        t = feed(w, steady(60, 0.34), start=t)
    reel = w.finish(t)
    assert reel.slow and not reel.events and not reel.is_boss
    assert reel.interactions == {"whirlpool": 1}
    assert "Rod interaction: whirlpool" in caplog.text and "Boss attack" not in caplog.text


def test_a_boss_taking_progress_still_counts_with_that_rod():
    w = watcher("Chasm-Stalker")
    t = feed(w, steady(120, 0.55))
    t = feed(w, steady(60, 0.3), start=t)               # the whirlpool never takes progress
    assert w.finish(t).is_boss


def test_only_a_drop_of_the_rods_own_size_is_the_rods():
    for after, boss in ((0.35, False), (0.15, True)):   # -20%: the split bar's sides; -40%: a boss
        w = watcher("Verdant Oath")
        t = feed(w, steady(120, 0.55))
        t = feed(w, steady(60, after), start=t)
        reel = w.finish(t)
        assert reel.is_boss is boss and (reel.interactions == {"split bar": 1}) is not boss


def test_a_rods_drop_is_not_a_new_reel():
    w = watcher("Verdant Oath")
    t = feed(w, steady(90, 0.3, rate=0.2))              # an ordinary fish
    t = feed(w, steady(8, 0.4, rate=0.2), start=t)
    assert w.recent_hit(t)


def test_a_slash_is_seen_by_the_progress_it_gives(caplog):
    w = watcher("Trident Rod")
    with caplog.at_level(logging.INFO, bosses.log.name):
        t = feed(w, steady(60, 0.3, rate=0.1))
        t = feed(w, steady(60, 0.46, rate=0.1), start=t)    # +6% in a blink
    assert w.finish(t).interactions == {"slash": 1}
    assert "Rod interaction: slash" in caplog.text


def test_progress_filling_normally_or_one_misread_is_no_slash():
    w = watcher("Trident Rod")
    t = feed(w, steady(60, 0.3, rate=0.2))
    t = feed(w, steady(1, 0.57), start=t)
    t = feed(w, steady(60, 0.5, rate=0.2), start=t)
    assert not w.finish(t).interactions


def test_the_whirlpools_color_is_never_learned_as_a_warning():
    looks = interactions.looks("Chasm-Stalker")
    assert looks and all(x.seen >= bosses.ROD_LOOK_MIN for x in looks)
    assert {x.zone for x in looks} >= {"above", "below"}


def test_the_engine_knows_the_picked_rods_interactions(tmp_path, monkeypatch):
    from fisch_macro.core import live_engine
    monkeypatch.setattr(bosses, "book", lambda b=bosses.BossBook(tmp_path / "b.json"): b)
    e = live_engine.LiveEngine.__new__(live_engine.LiveEngine)
    e.profile = {"rod": {"name": "Chasm-Stalker"}, "bosses": {"learn": True}}
    w = e._boss_watcher()
    assert [i.kind for i in w.interactions] == ["whirlpool"]
    assert any(105 - 1 <= x.hue <= 106 for x in w.spotter.rod_looks)


def test_the_boss_fights_page_shows_the_picked_rods_interactions(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from fisch_macro.ui.pages.bosses import rod_interactions_text
    QApplication.instance() or QApplication([])
    text = rod_interactions_text("Chasm-Stalker")
    assert "Chasm-Stalker" in text and "Whirlpool" in text
    assert "does nothing" in rod_interactions_text("Flimsy Rod")
