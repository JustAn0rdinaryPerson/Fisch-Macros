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


def test_mirror_sits_above_the_track_and_shrinks_guesses():
    from fisch_macro.core import trackview
    from fisch_macro.ui.reel_mirror import mirror_rect
    x, y, w, h = mirror_rect(909, 940, 571, 1349)
    assert (x, w, h) == (571, 778, 31)
    assert y + h < 909                                 # wholly above the real track
    g = vision.ReelReading(vision.Track(200, 230, 100, 860), 400.0, 350, 450)
    img = np.zeros((600, 1920, 3), np.uint8)
    out = trackview.scale_readings([g, None], trackview.shrink_factor(img))
    assert out[1] is None and out[0].bar_left == 175 and out[0].track.right == 430


def test_mirror_draws_read_and_guess(home, qapp):
    from PySide6.QtGui import QImage
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.reel_mirror import ReelMirror
    ctx = AppContext()
    ctl = ctx.controller
    m = ReelMirror(ctl)
    assert ctl._view_on
    s = _sample()
    s.guesses = [vision.ReelReading(s.readings[0].track, 410.0, 355, 455)]
    m.add(s)
    assert m.stats[0].summary()["found"] == 1.0
    img = QImage(1920, 1080, QImage.Format_ARGB32)
    img.fill(0)
    m.render(img)
    s2 = _sample()
    s2.readings = [None]                               # a frame it couldn't read: only the guess is drawn
    s2.guesses = [vision.ReelReading(s.readings[0].track, 410.0, 355, 455)]
    m.add(s2)
    m.render(img)
    m.add(_sample(ended=True))
    assert m.sample is None and m.stats[0].summary()["found"] is None
    m.close()
    assert not ctl._view_on
