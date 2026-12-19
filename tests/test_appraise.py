"""Auto Appraise: reads every button before clicking it, and stops on the goal or any surprise."""
from fisch_macro.core import appraise, invui, worth

WINDOW = (0, 0, 1920, 1080)
BUTTONS = [("Appraise", 655, 632, 50, 18), ("Fish", 712, 632, 30, 18), ("Enchant", 805, 632, 50, 18),
           ("Sell", 965, 632, 25, 18), ("All", 993, 632, 20, 18)]
CONFIRM = [("Appraise", 900, 795, 60, 18), ("for", 962, 795, 20, 18), ("23C$", 985, 795, 40, 18),
           ("Cancel", 862, 840, 50, 18), ("Confirm", 1005, 840, 55, 18)]


class Game:
    """A fake Fisch inventory: what each area shows, and what each click does."""

    def __init__(self, results, open_=True, confirm=True, cost="23C$"):
        self.open, self.confirm_up, self.results = open_, False, list(results)
        self.result = ""
        self.has_confirm, self.cost = confirm, cost
        self.clicks, self.taps = [], []

    def window(self):
        return WINDOW

    def grab(self, rect):
        return rect                               # the "picture" is just where it was taken

    def read(self, rect):
        x0, y0 = rect[0], rect[1]

        def inside(words):
            return [(t, x - x0, y - y0, w, h) for t, x, y, w, h in words
                    if rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]]
        if rect == invui.area("buttons", WINDOW):
            return inside(BUTTONS) if self.open and not self.confirm_up else []
        if rect == invui.area("confirm", WINDOW):
            words = [w if w[0] != "23C$" else (self.cost,) + w[1:] for w in CONFIRM]
            return inside(words) if self.confirm_up else []
        if rect == invui.area("result", WINDOW):
            return [(t, 10, 10, 10, 10) for t in self.result.split()]
        return []

    def tap(self, key):
        self.taps.append(key)
        self.open = not self.open
        return True

    def click(self, x, y):
        self.clicks.append((x, y))
        if not self.confirm_up and 640 <= x <= 760 and 620 <= y <= 660:
            self.confirm_up = self.has_confirm
        elif self.confirm_up and 1000 <= x <= 1070:
            self.confirm_up = False
            self.result = self.results.pop(0) if self.results else "Appraised Carrot Minnow Weight 1kg"
        elif self.confirm_up and 850 <= x <= 920:
            self.confirm_up = False
        return True


def run(game, goal, focused=lambda: True):
    inv = invui.Inventory(game.grab, game.read, game.window, game.tap, game.click, sleep=lambda s: None)
    clock = iter(range(0, 100000))
    job = appraise.Appraiser(inv, goal, worth.mutation_names(), sleep=lambda s: None,
                             clock=lambda: next(clock) * 0.1, focused=focused)
    return job.run(), job


def test_areas_follow_the_window():
    assert invui.area("buttons", WINDOW) == [590, 605, 720, 70]
    small = invui.area("buttons", (100, 50, 1280, 720))          # centered, from the bottom
    assert small[0] == round(100 + 640 + (590 - 960) * 720 / 1080) and small[1] == round(50 + 720 - 475 * 720 / 1080)
    right = invui.area("result", (0, 0, 2560, 1440))
    assert right[0] + right[2] <= 2560 and right[0] == round(2560 - 440 * 1440 / 1080)


def test_parsing_cost_and_result():
    assert appraise.parse_cost("Appraise for 23C$") == 23 and appraise.parse_cost("Appraise for 1.5K C$") == 1500
    assert appraise.parse_cost("nothing") is None
    r = appraise.parse_result("Appraised Carrot Minnow Weight Depressed 2.5kg", worth.mutation_names())
    assert r.kg == 2.5 and "Carrot" not in r.mutations            # the fish's own name doesn't count
    assert appraise.reached(appraise.Goal(["Carrot"]), r) == ""
    r = appraise.parse_result("Appraised Carrot Minnow Mutation Shiny Big 1.1kg", worth.mutation_names())
    assert appraise.reached(appraise.Goal(["shiny"]), r) == "got shiny"
    assert appraise.reached(appraise.Goal(["Big"]), r) == "got Big"   # words that aren't wiki mutations work too
    assert appraise.reached(appraise.Goal([], min_kg=1.0), r) == "weighs 1.1 kg"


def test_appraises_until_the_goal():
    game = Game(["Appraised Carrot Minnow Weight Depressed 2.5kg", "Appraised Carrot Minnow Mutation Shiny 2.6kg"])
    reason, job = run(game, appraise.Goal(["Shiny"], max_tries=10))
    assert reason == "done: got Shiny" and job.tries == 2 and job.spent == 46


def test_opens_the_inventory_first_and_gives_up_after_max_tries():
    game = Game([], open_=False)
    reason, job = run(game, appraise.Goal(["Shiny"], max_tries=3))
    assert game.taps == ["grave"] and job.tries == 3 and reason.startswith("tried 3 times")


def test_coin_limit_presses_cancel():
    game = Game([], cost="400C$")
    reason, job = run(game, appraise.Goal(["Shiny"], max_coins=1000))
    assert job.tries == 2 and job.spent == 800 and "limit" in reason and not game.confirm_up


def test_never_clicks_what_it_cannot_read():
    game = Game([], confirm=False)                     # no fish held: no Confirm box
    reason, job = run(game, appraise.Goal(["Shiny"]))
    assert "no Confirm box" in reason and job.tries == 0 and len(game.clicks) == 1
    game = Game([])
    game.read = lambda rect: []                        # nothing readable at all
    reason, job = run(game, appraise.Goal(["Shiny"]))
    assert game.clicks == [] and "couldn't open" in reason


def test_needs_a_goal_and_focus():
    reason, _ = run(Game([]), appraise.Goal())
    assert reason.startswith("no goal")
    reason, _ = run(Game([]), appraise.Goal(["Shiny"]), focused=lambda: False)
    assert "focused" in reason


def test_page_and_runner_refuse_to_start_without_windows_or_while_fishing(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.appraise import appraise_page
    ctx = AppContext()
    page = appraise_page(ctx)
    assert page is not None and not ctx.appraise.running
    assert ctx.appraise.start()                        # a reason, never a start, off Windows
    ctx.shutdown()


def test_stop_on_lists_only_what_the_appraiser_gives():
    picks = appraise.choices()
    assert "Scorched" in picks and "Shiny" in picks and "Sparkling" in picks
    assert "Atlantean" not in picks and "Aurora" not in picks       # can't be appraised
    known = {m.casefold() for m in worth.mutation_names()}
    assert all(p.casefold() in known for p in picks)                # spelled like the wiki's mutations
    assert appraise.pick(["scorched", "Atlantean", "SHINY"]) == ["Shiny", "Scorched"]
    assert appraise.pick("Scorched, Big") == ["Scorched"]           # older comma text still loads


def test_goal_reads_the_picked_list():
    goal = appraise.Goal.from_settings({"appraise.mutations": ["Scorched"], "appraise.min_kg": 0,
                                        "appraise.max_tries": 5, "appraise.max_coins": 0}.get)
    assert goal.mutations == ["Scorched"]
    result = appraise.parse_result("Appraised Scorched Resin Weight Depressed 2.5kg", worth.mutation_names())
    assert appraise.reached(goal, result) == "got Scorched"


def test_picking_a_mutation_on_the_page_is_saved(home, qapp):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.mutation_picker import MutationDialog
    from fisch_macro.ui.pages.appraise import appraise_page
    ctx = AppContext()
    page = appraise_page(ctx)
    row = page.block.rows["appraise.mutations"]
    dlg = MutationDialog([])
    dlg.search.setText("scorch")
    dlg._tick_only_match()
    assert dlg.picked() == ["Scorched"]
    row.mutations.changed.emit(dlg.picked())
    assert ctx.get("appraise.mutations") == ["Scorched"]
    assert appraise.Goal.from_settings(ctx.get).mutations == ["Scorched"]
    ctx.shutdown()


def test_typed_settings_are_saved(home, qapp):
    """Text and number boxes save what was typed when you leave them (this was lost before)."""
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.pages.appraise import appraise_page
    ctx = AppContext()
    page = appraise_page(ctx)
    row = page.block.rows["appraise.min_kg"]
    row.spin.setValue(12)
    row.spin.editingFinished.emit()
    assert ctx.get("appraise.min_kg") == 12
    row.reset_link.click()
    assert ctx.get("appraise.min_kg") == 0
    ctx.shutdown()
