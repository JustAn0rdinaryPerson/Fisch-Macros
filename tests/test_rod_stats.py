"""Per-rod stats over time: centering is saved with each catch, and grouped by rod and day."""
import sqlite3
import time

from fisch_macro.core.history import History
from fisch_macro.core.stats import CatchRecord


def test_rod_trend_groups_by_rod_and_day(tmp_path):
    h = History(tmp_path / "history.db")
    now = time.time()
    for i, (ok, cent) in enumerate([(True, 0.8), (False, 0.4), (True, None)]):
        h.add_catch(CatchRecord(now - i, ok, centered=cent), "Main", "Steady Rod", "", False)
    h.add_catch(CatchRecord(now - 3 * 86400, True, centered=0.9), "Main", "Steady Rod", "", False)
    h.add_catch(CatchRecord(now, False, reason="shake timeout"), "Main", "Steady Rod", "", False)   # not counted
    h.add_catch(CatchRecord(now, True, centered=0.5), "Alt", "Other Rod", "", True)
    days = h.rod_trend()
    steady = [d for d in days if d.rod == "Steady Rod"]
    assert [d.reels for d in steady] == [1, 3]
    assert steady[-1].caught == 2 and abs(steady[-1].rate - 2 / 3) < 1e-9
    assert abs(steady[-1].centered - 0.6) < 1e-9
    assert steady[0].day < steady[-1].day
    assert {d.rod for d in h.rod_trend(include_demo=False)} == {"Steady Rod"}
    assert {d.rod for d in h.rod_trend(profile="Alt")} == {"Other Rod"}


def test_old_history_gets_the_new_column(tmp_path):
    path = tmp_path / "history.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE catches (id INTEGER PRIMARY KEY, at REAL NOT NULL, profile TEXT NOT NULL, rod TEXT "
               "NOT NULL DEFAULT '', enchants TEXT NOT NULL DEFAULT '', ok INTEGER NOT NULL, fish TEXT NOT NULL "
               "DEFAULT '', kg REAL, kind TEXT NOT NULL DEFAULT '', reel_s REAL NOT NULL DEFAULT 0, overshoots "
               "INTEGER NOT NULL DEFAULT 0, too_slow INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '', "
               "demo INTEGER NOT NULL DEFAULT 0)")
    db.execute("INSERT INTO catches (at, profile, ok) VALUES (?, 'Main', 1)", (time.time(),))
    db.commit()
    db.close()
    h = History(path)
    h.add_catch(CatchRecord(time.time(), True, centered=0.7), "Main", "R", "", False)
    assert len(h.rod_trend()) == 2


def test_history_page_shows_rods(home, qapp):
    from PySide6.QtGui import QImage
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.history import HistoryPage
    ctx = AppContext()
    ctx.history.add_catch(CatchRecord(time.time(), True, centered=0.7), "Default", "Steady Rod", "", False)
    page = HistoryPage(ctx)
    assert page.rod_table.rowCount() == 1 and page.rod_table.item(0, 3).text() == "70%"
    assert page.rod_pick.currentData() == "Steady Rod" and page.rod_chart.days
    img = QImage(600, 220, QImage.Format_ARGB32)
    page.rod_chart.resize(600, 220)
    page.rod_chart.render(img)
