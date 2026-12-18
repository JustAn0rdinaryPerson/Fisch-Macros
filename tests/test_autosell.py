"""Auto Sell: between casts, opens the inventory, reads and presses Sell All, closes it."""
import time

from fisch_macro.core import invui, live_engine
from fisch_macro.core.live_engine import SELL_MAX_FAILS, LiveEngine
from test_appraise import WINDOW, Game


class Reader:
    available = True

    def __init__(self, game):
        self.words = game.read


class Grabber:
    def __init__(self, game):
        self.grab = game.grab


class Keys:
    def __init__(self, game):
        self.tap_key, self.click_at = game.tap, game.click

    def release_all(self):
        pass


class SellGame(Game):
    """Sell All: optionally asks to confirm, then the fish are gone."""

    def __init__(self, confirm=False, **kw):
        super().__init__([], open_=False, **kw)
        self.sell_confirm, self.sold = confirm, 0

    def click(self, x, y):
        if self.open and not self.confirm_up and 950 <= x <= 1020 and 620 <= y <= 660:
            self.clicks.append((x, y))
            if self.sell_confirm:
                self.confirm_up = True
            else:
                self.sold += 1
            return True
        if self.confirm_up and 1000 <= x <= 1070:
            self.clicks.append((x, y))
            self.confirm_up = False
            self.sold += 1
            return True
        return super().click(x, y)


def engine(game, monkeypatch, **selling):
    eng = LiveEngine()
    eng.profile = {"selling": dict({"enabled": True, "every_catches": 2, "every_minutes": 0}, **selling)}
    eng.input = Keys(game)
    eng._reader = Reader(game)
    eng._sleep = lambda s: None
    eng._settle = lambda force=False: None
    monkeypatch.setattr(live_engine.win32, "foreground_roblox", lambda: 1)
    monkeypatch.setattr(live_engine.win32, "client_rect", lambda h: WINDOW)
    monkeypatch.setattr(invui, "OPEN_WAIT_S", 0)
    eng._sold_time = time.monotonic()
    return eng


def test_sells_after_enough_catches_and_closes_the_inventory(monkeypatch):
    game = SellGame()
    eng = engine(game, monkeypatch)
    eng._catches = 1
    eng._maybe_sell(Grabber(game))
    assert game.sold == 0 and game.taps == []                 # not yet
    eng._catches = 2
    eng._maybe_sell(Grabber(game))
    assert game.sold == 1 and game.taps == ["grave", "grave"] and not game.open
    eng._catches = 3
    eng._maybe_sell(Grabber(game))
    assert game.sold == 1                                      # counted from the last sale


def test_presses_confirm_when_a_box_asks(monkeypatch):
    game = SellGame(confirm=True)
    eng = engine(game, monkeypatch)
    eng._catches = 2
    eng._maybe_sell(Grabber(game))
    assert game.sold == 1 and not game.open


def test_off_or_unreadable_never_clicks(monkeypatch):
    game = SellGame()
    eng = engine(game, monkeypatch, enabled=False)
    eng._catches = 99
    eng._maybe_sell(Grabber(game))
    assert game.taps == [] and game.clicks == []
    eng = engine(game, monkeypatch)
    game.read = lambda rect: []                                # the button can't be read
    eng._reader = Reader(game)
    for i in range(SELL_MAX_FAILS + 2):
        eng._catches += 2
        eng._maybe_sell(Grabber(game))
    assert game.clicks == [] and eng._sell_fails == SELL_MAX_FAILS
    assert len(game.taps) == 2 * SELL_MAX_FAILS and not game.open   # opened and shut again each time, then gave up


def test_sells_on_time_too(monkeypatch):
    game = SellGame()
    eng = engine(game, monkeypatch, every_catches=0, every_minutes=10)
    eng._maybe_sell(Grabber(game))
    assert game.sold == 0
    eng._sold_time -= 601
    eng._maybe_sell(Grabber(game))
    assert game.sold == 1
