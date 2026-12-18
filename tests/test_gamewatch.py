"""Roblox closing or disconnecting stops the macro, and a put-away rod is taken out again."""
from fisch_macro.core import gamewatch, win32
from fisch_macro.core.engine import FishingEngine, SessionController
from fisch_macro.core.live_engine import ROD_MISSES, ROD_PRESSES, LiveEngine


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def step(self, s=gamewatch.CHECK_EVERY_S):
        self.t += s


def _log(folder, name="0.751_20261217T222956Z_Player_77D45_last.log", text="started\n"):
    folder.mkdir(exist_ok=True)
    p = folder / name
    p.write_text(text, encoding="utf-8")
    return p


def _append(p, text):
    with open(p, "a", encoding="utf-8") as f:
        f.write(text)


def test_newest_player_log_skips_the_crash_handler(tmp_path):
    a = _log(tmp_path, "a_Player_1_last.log")
    _log(tmp_path, "b_Player_2_CrashHandler_last.log")
    _log(tmp_path, "notes.txt")
    assert gamewatch.newest_log(tmp_path) == a
    assert gamewatch.newest_log(tmp_path / "missing") is None and gamewatch.newest_log(None) is None


def test_log_tail_reads_only_new_whole_lines(tmp_path):
    p = _log(tmp_path, text="old Client:Disconnect\n")
    tail = gamewatch.LogTail(p)
    assert tail.new_lines() == []                      # what was there before the session doesn't count
    _append(p, "one\ntw")
    assert tail.new_lines() == ["one"]
    _append(p, "o\n")
    assert tail.new_lines() == ["two"]
    p.write_text("x\n", encoding="utf-8")              # Roblox started a new file over it
    assert tail.new_lines() == ["x"]


def test_window_gone_twice_means_closed(tmp_path):
    clock, up = Clock(), [True]
    w = gamewatch.GameWatch(lambda: up[0], tmp_path, clock)
    assert w.poll() == ""
    up[0] = False
    clock.step()
    assert w.poll() == ""                              # one miss can be a blink
    clock.step(1)
    assert w.poll() == ""                              # it only looks every few seconds
    clock.step()
    assert w.poll() == "Roblox closed or crashed"


def test_disconnect_counts_but_a_teleport_does_not(tmp_path):
    p = _log(tmp_path / "logs")
    clock = Clock()
    w = gamewatch.GameWatch(lambda: True, tmp_path / "logs", clock)
    _append(p, "2026 [DFLog::NetworkClient] Client:Disconnect\n")
    assert w.poll() == ""
    _append(p, "2026 [FLog::Output] ! Joining game 'abc' place 1 at 10.0.0.1\n")    # a teleport
    for _ in range(8):
        clock.step()
        assert w.poll() == ""
    _append(p, "2026 [FLog::Network] Lost connection with reason : server shut down\n")
    clock.step()
    assert w.poll() == ""
    clock.step(gamewatch.REJOIN_GRACE_S)
    assert "disconnected" in w.poll()


def test_watch_without_any_log_still_checks_the_window(tmp_path):
    w = gamewatch.GameWatch(lambda: True, tmp_path / "none", Clock())
    assert w.poll() == "" and w.tail.path is None


class _Eng(FishingEngine):
    pass


def test_controller_stops_with_trouble_when_the_watch_says_so():
    ctl = SessionController(_Eng(), lambda: ("Default", {"safety": {"idle_timeout_s": 999}}))
    problem = [""]

    class W:
        def poll(self):
            return problem[0]
    ctl.make_watch = W
    ended = []
    ctl.session_ended.connect(lambda stats, reason: ended.append(reason))
    ctl.start()
    ctl._on_tick()
    assert ctl.running
    problem[0] = "Roblox closed or crashed"
    ctl._on_tick()
    assert not ctl.running and ctl.trouble and ended == ["Roblox closed or crashed"]
    ctl.start()                                       # a new start clears it
    ctl.stop()
    assert not ctl.trouble


def test_watch_can_be_turned_off():
    ctl = SessionController(_Eng(), lambda: ("Default", {"safety": {"stop_on_disconnect": False}}))
    ctl.make_watch = lambda: 1 / 0
    ctl.start()
    assert ctl.running and ctl.watch is None
    ctl.stop()


class _Keys:
    def __init__(self):
        self.taps = []

    def tap_key(self, name):
        self.taps.append(name)
        return True

    def release_all(self):
        pass


def _engine(slot):
    eng = LiveEngine()
    eng.profile = {"casting": {"rod_slot": slot}}
    eng.input = _Keys()
    eng._check = lambda: None
    eng._sleep = lambda s: None
    return eng


def test_rod_is_taken_out_again_after_misses_but_not_forever():
    eng = _engine(2)
    eng._rod_missing("no power bar")
    assert eng.input.taps == []                        # one miss is not enough
    eng._rod_missing("no power bar")
    assert eng.input.taps == ["2"]
    for _ in range(ROD_MISSES * (ROD_PRESSES + 3)):
        eng._rod_missing("no bite")
    assert eng.input.taps == ["2"] * ROD_PRESSES       # the key toggles the rod, so it gives up
    eng._rod_ok()                                      # the rod works again: it may press later
    for _ in range(ROD_MISSES):
        eng._rod_missing("no bite")
    assert len(eng.input.taps) == ROD_PRESSES + 1


def test_rod_slot_off_never_presses_and_digits_have_scan_codes():
    eng = _engine(0)
    for _ in range(6):
        eng._rod_missing("no power bar")
    assert eng.input.taps == []
    assert win32.SCAN["1"] == 0x02 and win32.SCAN["9"] == 0x0A
