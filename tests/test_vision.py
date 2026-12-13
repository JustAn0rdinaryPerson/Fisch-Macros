"""Detection, reel control and the input guard, tested on drawn pictures (no game, no real input)."""
import numpy as np
import cv2

from fisch_macro.core import vision, win32
from fisch_macro.core.reel import Pwm, ReelController

BG = (120, 80, 30)          # sea blue-ish, BGR
WHITE = (255, 255, 255)
BAR = (240, 240, 240)
FISH = vision.hex_to_bgr("#434B5B")


def blank(w=1000, h=860):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = BG
    return img


def test_hex_to_bgr():
    assert vision.hex_to_bgr("#434B5B") == (0x5B, 0x4B, 0x43)


def test_finds_round_shake_buttons_and_ignores_thin_streaks():
    img = blank()
    cv2.circle(img, (300, 200), 50, WHITE, -1)
    cv2.circle(img, (700, 500), 45, WHITE, -1)
    cv2.line(img, (50, 700), (900, 700), WHITE, 3)        # a thin white line, not a button
    cv2.circle(img, (100, 100), 6, WHITE, -1)              # a speck, too small
    found = vision.find_shake_buttons(img, "#FFFFFF", 20)
    centers = sorted(b.center for b in found)
    assert len(centers) == 2
    assert abs(centers[0][0] - 300) <= 2 and abs(centers[0][1] - 200) <= 2
    assert abs(centers[1][0] - 700) <= 2


def test_no_buttons_on_empty_water():
    assert vision.find_shake_buttons(blank(), "#FFFFFF", 20) == []


def draw_reel(img, bar_left, bar_w, fish_x, y=760):
    cv2.rectangle(img, (110, y - 15), (890, y + 15), (40, 40, 40), -1)              # track
    cv2.rectangle(img, (bar_left, y - 15), (bar_left + bar_w, y + 15), BAR, -1)     # your bar
    cv2.rectangle(img, (fish_x - 10, y - 12), (fish_x + 10, y + 12), FISH, -1)      # fish
    return img


def test_reel_fish_inside_bar():
    r = vision.find_reel(draw_reel(blank(), 400, 234, 500), "#F0F0F0", "#434B5B", 20)
    assert r and r.bar_found
    assert abs(r.fish_x - 500) <= 1
    assert abs(r.bar_left - 400) <= 2 and abs(r.bar_right - 634) <= 2
    assert r.fish_inside


def test_reel_fish_right_of_bar():
    r = vision.find_reel(draw_reel(blank(), 200, 234, 800), "#F0F0F0", "#434B5B", 20)
    assert r and r.bar_found and not r.fish_inside
    assert r.error() > 300


def test_no_reel_when_nothing_on_screen():
    assert vision.find_reel(blank(), "#F0F0F0", "#434B5B", 20) is None


def test_reel_scales_with_resolution():
    big = cv2.resize(draw_reel(blank(), 400, 234, 520), None, fx=1.333, fy=1.333, interpolation=cv2.INTER_NEAREST)
    r = vision.find_reel(big, "#F0F0F0", "#434B5B", 20, scale=1.333)
    assert r and r.fish_inside


def test_annotate_keeps_size():
    img = draw_reel(blank(), 400, 234, 500)
    out = vision.annotate(img, [vision.Box(1, 1, 50, 50)], vision.find_reel(img, "#F0F0F0", "#434B5B", 20))
    assert out.shape == img.shape


def test_read_image_file_refuses_non_images(tmp_path):
    bad = tmp_path / "x.png"
    bad.write_bytes(b"not a picture")
    try:
        vision.read_image_file(str(bad))
    except ValueError:
        pass
    else:
        raise AssertionError("expected a ValueError")
    good = tmp_path / "ok.png"
    good.write_bytes(cv2.imencode(".png", blank(20, 10))[1].tobytes())
    assert vision.read_image_file(str(good)).shape == (10, 20, 3)


def test_controllers_push_toward_the_fish():
    for kind in ("simple", "proportional", "pd"):
        c = ReelController(kind, 0.5, 0.2, 8)
        assert c.update(200, 200, 1 / 60, 400) > 0.5      # fish right: hold more
        c.reset()
        assert c.update(-200, 200, 1 / 60, 400) < 0.5     # fish left: hold less
        c.reset()
        assert c.update(3, 200, 1 / 60, 400) == 0.5       # inside the dead zone: hover


def test_pwm_duty():
    p = Pwm()
    held = sum(p.step(0.3) for _ in range(100))
    assert 28 <= held <= 32
    assert p.step(1.0) and not p.step(0.0)


def test_input_sends_nothing_when_guard_fails():
    inp = win32.Input(lambda: False)
    assert inp.mouse_down() is False
    assert not inp.mouse_held
    assert inp.click_at(10, 10) is False
    assert inp.tap_key("enter") is False


def test_no_roblox_window_off_windows():
    if not win32.IS_WINDOWS:
        assert win32.foreground_roblox() is None
        assert win32.client_rect(None) is None
