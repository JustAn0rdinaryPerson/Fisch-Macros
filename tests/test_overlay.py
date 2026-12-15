"""Live overlay: maps reel readings onto the screen, shares the engine's frames with Reel tracking."""
import numpy as np

from fisch_macro.core import vision
from fisch_macro.core.trackview import ReelSample


def _sample(ended=False):
    img = np.zeros((300, 960, 3), np.uint8)          # a 1920x600 region shrunk by half
    track = vision.Track(200, 230, 100, 860)
    r = vision.ReelReading(track, 400.0, 350, 450, 0.5)
    return ReelSample(1.0, img, [r], [True], ended, region=(0, 400, 1920, 600))


def test_points_map_to_the_screen():
    from fisch_macro.ui.overlay import to_screen
    s = _sample()
    assert to_screen(s, 100, 200) == (200, 800)
    assert to_screen(ReelSample(1.0, None), 1, 1) is None


def test_overlay_draws_and_counts_as_a_viewer(home, qapp):
    from PySide6.QtGui import QImage, QPainter
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.overlay import LiveOverlay
    from fisch_macro.ui.reel_view import ReelView
    ctx = AppContext()
    ctl = ctx.controller
    view = ReelView(ctl)
    ov = LiveOverlay(ctl)
    assert ctl._view_on
    ov.add(_sample())
    img = QImage(400, 300, QImage.Format_ARGB32)
    ov.render(img)                                    # paints without errors
    ov.close()
    assert ctl._view_on                               # Reel tracking is still open
    view.close()
    assert not ctl._view_on
    ov2 = LiveOverlay(ctl)
    ov2.add(_sample(ended=True))
    assert ov2.sample is None
    ov2.close()
