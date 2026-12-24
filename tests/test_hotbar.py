"""The hotbar: the game hides it during a reel and shows it again the moment the reel is decided."""
import cv2
import fakegame as fg
import pytest

from fisch_macro.core import vision

WINDOW = (1920, 1080)


@pytest.mark.parametrize("slots", [9, 6, 5])
@pytest.mark.parametrize("scene", [fg.scene, fg.dark_scene, fg.castbound_scene])
def test_hotbar_is_seen(scene, slots):
    img = scene()
    assert not vision.hotbar_shown(img, (0, 0), WINDOW)
    fg.hotbar(img, slots)
    assert vision.hotbar_shown(img, (0, 0), WINDOW)
    assert vision.hotbar_shown(img[690:1080], (0, 690), WINDOW)       # the strip watched while reeling
    assert not vision.hotbar_shown(img[600:1000], (0, 600), WINDOW)   # a strip that ends above it


@pytest.mark.parametrize("scale", [2 / 3, 0.934, 4 / 3])
def test_hotbar_at_other_screen_sizes(scale):
    img = fg.scene()
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    assert not vision.hotbar_shown(small, (0, 0), small.shape[1::-1], scale)
    fg.hotbar(img)
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    assert vision.hotbar_shown(small, (0, 0), small.shape[1::-1], scale)


def test_a_closing_reel_sliding_over_the_hotbar():
    for top in (909, 940, 970):
        img = fg.scene()
        fg.reel(img, 851, 960, progress=0.98, top=top)
        assert not vision.hotbar_shown(img, (0, 0), WINDOW), top
        img = fg.scene()
        fg.hotbar(img)
        fg.reel(img, 851, 960, progress=0.98, top=top)
        assert vision.hotbar_shown(img, (0, 0), WINDOW), top
