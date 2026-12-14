"""The Reel tracking window's data: samples from the engine and the rolling tracking numbers."""
import time

import fakegame as fg
from fisch_macro.core import vision
from fisch_macro.core.trackview import ReelSample, Throttle, TrackStats, shrink


def _reading(bar_left, fish_x, left=100, width=800):
    return vision.ReelReading(vision.Track(900, 931, left, left + width), fish_x, bar_left, bar_left + 200, 0.5)


def test_stats_count_inside_found_and_presses():
    st = TrackStats(window_s=10)
    for i in range(10):
        st.add(i * 0.1, _reading(300, 400 if i < 8 else 700), held=i % 2 == 0)
    st.add(1.0, None, held=False)
    s = st.summary()
    assert abs(s["seen"] - 10 / 11) < 1e-9 and s["found"] == 1.0
    assert abs(s["inside"] - 0.8) < 1e-9 and s["presses"] > 5
    st.add(30.0, _reading(300, 400), held=False)          # old points drop out of the window
    assert len(st.points) == 1


def test_shrink_scales_readings_and_throttle_limits_rate():
    img = fg.scene()
    small, rs = shrink(img, [_reading(300, 400), None])
    assert small.shape[1] == 960 and rs[1] is None
    assert rs[0].track.left == 50 and rs[0].bar_left == 150 and rs[0].fish_x == 200
    t = [0.0]
    gate = Throttle(fps=10, clock=lambda: t[0])
    hits = 0
    for i in range(100):
        t[0] = i * 0.01
        hits += gate.ready()
    assert hits == 10


def test_reel_view_draws_a_sample(qtbot=None):
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from fisch_macro.ui.reel_view import ReelView
    app = QApplication.instance() or QApplication([])

    class Ctl(QObject):
        reel_sample = Signal(object)
        view = None

        def set_view(self, on):
            self.view = on

    ctl = Ctl()
    view = ReelView(ctl)
    assert ctl.view is True
    img = fg.scene()
    fg.waraxe_reels(img, (100, 700), (300, 150), (0.3, 0.6))
    readings = list(vision.find_dual_reels(img, "#454958", 25))
    for i in range(20):
        small, rs = shrink(img, readings)
        ctl.reel_sample.emit(ReelSample(time.monotonic() + i * 0.04, small, rs, [i % 3 == 0, False]))
    app.processEvents()
    assert view.reeling and view.stats[0].summary()["found"] == 1.0
    view.resize(720, 420)
    pix = view.grab()
    assert not pix.isNull()
    ctl.reel_sample.emit(ReelSample(time.monotonic(), None, [], [], ended=True))
    assert not view.reeling
    view.close()
    app.processEvents()
    assert ctl.view is False
