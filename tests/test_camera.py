from fisch_macro.core import camera


class FakeInput:
    def __init__(self, allow=lambda n: True):
        self.log = []
        self.allow = allow

    def _ok(self):
        return self.allow(len(self.log))

    def point_at(self, x, y):
        self.log.append(("point", x, y))
        return self._ok()

    def scroll(self, n):
        self.log.append(("scroll", n))
        return self._ok()

    def right_drag(self, dx, dy):
        self.log.append(("drag", dx, dy))
        return self._ok()


def test_reset_zooms_in_fully_then_out_then_tilts():
    inp = FakeInput()
    ok = camera.reset(inp, camera.CameraPlan(zoom_out=6, tilt_px=100), (960, 540), sleep=lambda s: None,
                      over_roblox=lambda x, y: True)
    assert ok
    assert inp.log[0] == ("point", 960, 540)
    scrolls = [e[1] for e in inp.log if e[0] == "scroll"]
    assert scrolls == [1] * camera.ZOOM_IN_NOTCHES + [-1] * 6
    drags = [e for e in inp.log if e[0] == "drag"]
    assert drags == [("drag", 0, camera.TILT_LIMIT_PX), ("drag", 0, -100)]


def test_reset_skipped_when_roblox_is_covered():
    inp = FakeInput()
    assert not camera.reset(inp, camera.CameraPlan(6, 100), (10, 10), sleep=lambda s: None,
                            over_roblox=lambda x, y: False)
    assert not any(e[0] in ("scroll", "drag") for e in inp.log)


def test_reset_stops_when_input_is_refused():
    inp = FakeInput(allow=lambda n: n < 5)      # focus lost part way through zooming in
    assert not camera.reset(inp, camera.CameraPlan(6, 100), (0, 0), sleep=lambda s: None)
    assert len(inp.log) == 5


def test_plan_from_profile_settings():
    profile = {"casting": {"camera_zoom_notches": 4, "camera_tilt_px": 0}}
    plan = camera.CameraPlan.from_settings(lambda g, k, d=None: profile.get(g, {}).get(k, d))
    assert plan == camera.CameraPlan(4, 0)
