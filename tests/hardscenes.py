"""Hard backgrounds for the detection tests: bright snow and ice, lava, night, sparkles and busy
effects, drawn from scratch (no game art). The minigames are then drawn over them with fakegame,
the way the game draws them: the reel track and the shake button are see-through, the bar and the
cast power bar are opaque.

Each scene takes a seed, so a failing case can be drawn again exactly."""
import cv2
import numpy as np

W, H = 1920, 1080


def _noise(rng, img, amount):
    return cv2.add(img, rng.integers(0, amount, img.shape, dtype=np.uint8))


def snow(seed=0):
    """Bright white snow with soft grey drifts and glittering flakes."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (228, 228, 234), np.uint8)
    for _ in range(40):
        c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
        cv2.ellipse(img, c, (int(rng.integers(60, 300)), int(rng.integers(20, 90))), float(rng.integers(0, 180)),
                    0, 360, tuple(int(v) for v in rng.integers(190, 215, 3)), -1)
    img = cv2.GaussianBlur(img, (0, 0), 6)
    for _ in range(900):
        cv2.circle(img, (int(rng.integers(0, W)), int(rng.integers(0, H))), int(rng.integers(1, 3)), (255, 255, 255), -1)
    return _noise(rng, img, 10)


def ice(seed=0):
    """Pale blue ice with white cracks and bright glints."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (232, 214, 176), np.uint8)
    for _ in range(70):
        pts = np.cumsum(rng.integers(-60, 61, (6, 2)), axis=0) + rng.integers(0, (W, H), 2)
        cv2.polylines(img, [pts.astype(np.int32)], False, (255, 250, 240), int(rng.integers(1, 4)))
    for _ in range(25):
        c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
        cv2.circle(img, c, int(rng.integers(20, 120)), (210, 180, 130), -1)
    img = cv2.GaussianBlur(img, (0, 0), 2)
    for _ in range(300):
        cv2.circle(img, (int(rng.integers(0, W)), int(rng.integers(0, H))), 2, (255, 255, 255), -1)
    return _noise(rng, img, 12)


def lava(seed=0):
    """Dark rock split by glowing orange and yellow cracks."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (30, 32, 45), np.uint8)
    glow = np.zeros_like(img)
    for _ in range(45):
        pts = np.cumsum(rng.integers(-90, 91, (8, 2)), axis=0) + rng.integers(0, (W, H), 2)
        cv2.polylines(glow, [pts.astype(np.int32)], False, (0, int(rng.integers(90, 200)), 255), int(rng.integers(3, 14)))
    for _ in range(20):
        cv2.circle(glow, (int(rng.integers(0, W)), int(rng.integers(0, H))), int(rng.integers(20, 80)), (40, 200, 255), -1)
    img = cv2.add(img, cv2.GaussianBlur(glow, (0, 0), 4))
    return _noise(rng, img, 14)


def night(seed=0):
    """A dark, grainy night scene."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (26, 20, 22), np.uint8)
    for _ in range(30):
        c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
        cv2.circle(img, c, int(rng.integers(40, 200)), tuple(int(v) for v in rng.integers(30, 60, 3)), -1)
    return _noise(rng, cv2.GaussianBlur(img, (0, 0), 8), 16)


def sparkles(seed=0):
    """Mid-tone water covered in bright colored stars and specks (effects, coins, glints)."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (150, 120, 90), np.uint8)
    for _ in range(600):
        c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
        col = tuple(int(v) for v in rng.integers(120, 256, 3))
        r = int(rng.integers(2, 9))
        cv2.line(img, (c[0] - r, c[1]), (c[0] + r, c[1]), col, 2)
        cv2.line(img, (c[0], c[1] - r), (c[0], c[1] + r), col, 2)
    return _noise(rng, img, 10)


def busy(seed=0):
    """Random bright shapes, lines and color blocks all over (a crowded, flashy spot)."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (120, 130, 140), np.uint8)
    for _ in range(160):
        col = tuple(int(v) for v in rng.integers(0, 256, 3))
        x, y = int(rng.integers(0, W)), int(rng.integers(0, H))
        kind = rng.integers(0, 3)
        if kind == 0:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(10, 160)), y + int(rng.integers(10, 120))), col, -1)
        elif kind == 1:
            cv2.line(img, (x, y), (x + int(rng.integers(-300, 300)), y + int(rng.integers(-300, 300))), col,
                     int(rng.integers(2, 10)))
        else:
            cv2.circle(img, (x, y), int(rng.integers(5, 60)), col, -1)
    return _noise(rng, img, 10)


SCENES = {"snow": snow, "ice": ice, "lava": lava, "night": night, "sparkles": sparkles, "busy": busy}


def see_through_shake(img, cx, cy, r=62):
    """A shake button the way the game draws it: a see-through dark disk, a thin white ring and
    SHAKE writing, so its fill changes with what is behind it."""
    disk = np.zeros(img.shape[:2], np.uint8)
    cv2.circle(disk, (cx, cy), r, 255, -1)
    dark = (img.astype(np.float32) * 0.35 + np.array((62, 68, 90), np.float32) * 0.45).astype(np.uint8)
    img[disk > 0] = dark[disk > 0]
    cv2.circle(img, (cx, cy), r - 6, (240, 240, 240), 1)
    cv2.putText(img, "SHAKE", (cx - 48, cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (245, 245, 245), 2)
    return img


def glow_stripes(seed=0):
    """Bright diagonal glowing stripes in white and green (a hatched event floor or a glowing sign)."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (205, 214, 200), np.uint8)
    img = _noise(rng, img, 20)
    for i in range(-H, W, 70):
        color = (240, 255, 240) if (i // 70) % 2 else (120, 235, 120)
        cv2.line(img, (i, H), (i + H, 0), color, 22)
    return cv2.GaussianBlur(img, (0, 0), 1.5)


def green_floor(seed=0):
    """Glowing green ground on top with grey rock under it (a rainbow lava pool)."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), (40, 240, 20), np.uint8)
    img[560:] = (120, 115, 125)
    return _noise(rng, img, 18)


def event_banner(img, text="Santa has arrived near the island!"):
    """The server event banner at the top middle: big white text with a dark outline."""
    for color, th in (((20, 20, 20), 6), ((255, 255, 255), 2)):
        cv2.putText(img, text, (560, 110), cv2.FONT_HERSHEY_SIMPLEX, 1.4, color, th, cv2.LINE_AA)
    cv2.putText(img, "A strange whirlpool has opened.", (640, 170), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                (225, 225, 225), 2, cv2.LINE_AA)
    return img


def hotbar(img):
    """The item hotbar along the bottom: a row of dark square slots with names in them."""
    for i in range(9):
        x = 650 + i * 70
        cv2.rectangle(img, (x, 1010), (x + 66, 1078), (38, 34, 36), -1)
        cv2.rectangle(img, (x, 1010), (x + 66, 1078), (90, 90, 90), 1)
        cv2.putText(img, f"{i + 1}", (x + 4, 1026), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (240, 240, 240), 1)
    return img


def overhead_text_smear(img, y=535, x0=900, x1=1300):
    """The dark smear behind the text that floats over your head after a catch. It is drawn over
    everything, the cast power bar included."""
    band = img[y - 18:y + 18, x0:x1].astype(np.float32)
    fade = np.abs(np.arange(-18, 18))[:, None, None] / 18.0
    img[y - 18:y + 18, x0:x1] = (band * (0.55 + 0.45 * fade)).astype(np.uint8)
    cv2.putText(img, "Cold and sharp!", (x0 + 10, y + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (240, 240, 240), 2)
    return img


def tinted_reel(img, bar_left=770, bar_w=370, fish_x=958, top=909):
    """A reel whose track is a pale purple-grey tint that lets most of the scene through (~70%),
    with a lavender bar and a pale pink capsule for the fish (seen live, 2026-12-14)."""
    left, right, h = 572, 1348, 30
    roi = img[top:top + h, left:right].astype(np.float32)
    img[top:top + h, left:right] = (roi * 0.45 + np.array((84, 72, 86)) * 0.3).astype(np.uint8)
    img[top - 4:top + h, bar_left:bar_left + bar_w] = (246, 180, 222)
    cv2.rectangle(img, (fish_x - 5, top - 22), (fish_x + 5, top + h + 14), (205, 190, 245), -1)
    return img


def yarn_reel(img, bar_left=571, bar_w=316, fish_x=1095, progress=0.2, top=908):
    """A reel like Nico's Yarncaster's: a pale see-through track that lightens the scene, a pastel
    bar in a light frame that sticks out ~8 px above and below the track, a pink fish line with a
    round head, and a white progress fill over a pastel gradient (no dark part anywhere)."""
    left, right, h = 571, 1349, 32
    roi = img[top:top + h, left:right].astype(np.float32)
    img[top:top + h, left:right] = (roi * 0.35 + np.array((215, 200, 225)) * 0.65).astype(np.uint8)
    cv2.rectangle(img, (bar_left, top - 8), (bar_left + bar_w - 1, top + h + 7), (200, 220, 250), -1)
    for i in range(bar_w - 6):
        img[top - 5:top + h + 5, bar_left + 3 + i] = (150 + 80 * i // bar_w, 170, 245 - 60 * i // bar_w)
    cv2.rectangle(img, (fish_x - 3, top - 20), (fish_x + 3, top + h + 14), (140, 120, 245), -1)
    cv2.circle(img, (fish_x, top - 26), 13, (160, 140, 250), -1)
    px0, py = 750, top + 70
    for i in range(420):
        img[py:py + 9, px0 + i] = (230 - i // 5, 200, 225 - i // 8)
    img[py:py + 9, px0:px0 + int(420 * progress)] = 255
    return img
