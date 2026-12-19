"""An overnight run (thousands of catches) must not slow the app down or freeze it when stopped."""
import logging
import threading
import time

from fisch_macro.core.stats import CatchRecord

# Misread catch messages like the ones from a real overnight run: each one is slow to match.
GARBLED = ["Noxious Carrot Nose at Ikg (132) caught a-Noxious Pinecone",
           "Big Früen Chr7Qfiiä'SEé Trout", "Noxious Coal Cod at 1.414 (i25) Extra You just caught a Noxi",
           "You just caugfita Noxious Marshmallow Mahi"]


def test_pricing_a_long_run_matches_each_name_once():
    from fisch_macro.discord import answers
    records = [CatchRecord(time.time(), True, fish=GARBLED[i % len(GARBLED)], kg=1.5) for i in range(3000)]
    answers.run_worth(records[:len(GARBLED)])          # first sight of each name
    start = time.perf_counter()
    for _ in range(3):                                  # the board every 15 s, then the summary on stop
        answers.run_worth(records)
    assert time.perf_counter() - start < 2.0


def test_cached_names_cant_be_changed_by_callers():
    from fisch_macro.core import worth
    hit = worth.identify("Crystäl Corydoras")
    assert hit is not None
    hit[0].append("Shiny")
    assert worth.identify("Crystäl Corydoras")[0] == []


def test_rod_keeps_a_bounded_fish_list(home):
    from fisch_macro.core import tuning
    store = tuning.LearningStore(home / "learned.json")
    t = tuning.RodTuner(store, "P", {"rod": {"name": "Toxinburst Rod"}})
    for i in range(tuning.MAX_FISH + 50):
        t.record_fish(f"Fish {i}", 1.0, True, None)
    assert len(t.state.fish) == tuning.MAX_FISH
    t.record_fish("Fish 0", 1.0, True, None)            # a known one still counts
    assert t.state.fish["Fish 0"].caught == 2
    raw = t.state.to_json()
    raw["fish"].update({f"junk {i}": {"caught": 1} for i in range(300)})
    assert len(tuning.RodState.from_json(t.state.key, raw).fish) == tuning.MAX_FISH


def test_history_page_waits_until_it_is_shown(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.history import HistoryPage
    ctx = AppContext()
    page = HistoryPage(ctx)
    calls = []
    page.refresh = lambda: calls.append(1)
    for _ in range(20):
        ctx.history_changed.emit()
    page._refresh_if_shown()
    assert calls == []                                  # hidden: nothing rebuilt per catch
    page.show()
    qapp.processEvents()
    assert calls == [1]                                 # rebuilt once when you open it
    page.hide()


def test_unexpected_thread_errors_are_logged(home):
    from fisch_macro.core import logbus
    log = logbus.setup(logbus.LogBus())
    seen = []

    class Keep(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    log.addHandler(Keep(logging.CRITICAL))
    t = threading.Thread(target=lambda: 1 / 0, name="boom")
    t.start()
    t.join()
    assert any("boom" in m for m in seen)
    assert logbus._crash_file is not None          # a hard crash leaves its trace in crash.log
