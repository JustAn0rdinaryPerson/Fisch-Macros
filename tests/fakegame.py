"""Draws pictures that look like Fisch's shake buttons and reel minigame at 1920x1080.

Sizes and colors are the ones measured from real game recordings (see
fisch_macro/core/vision.py), drawn from scratch so no game art is stored here.
"""
import cv2
import numpy as np

WATER = (215, 160, 150)          # light blue-lilac water, BGR
WOOD = (150, 135, 140)
TRACK = (32, 28, 33)
FISH_LINE = (88, 73, 69)         # #454958
SHAKE_FILL = (90, 68, 62)        # #3E445A
WHITE = (241, 241, 241)
BROWN = (55, 63, 94)


def scene(w=1920, h=1080):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = WATER
    img[int(h * 0.6):] = WOOD
    return img


def shake_button(img, cx, cy, r=62):
    cv2.circle(img, (cx, cy), r, SHAKE_FILL, -1)
    cv2.circle(img, (cx, cy), r - 6, (240, 240, 240), 1)
    cv2.putText(img, "SHAKE", (cx - 48, cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (245, 245, 245), 2)
    return img


def reel(img, bar_left, fish_x, bar_w=218, bar_color=WHITE, progress=0.3, top=909):
    left, right, bottom = 571, 1349, top + 32
    cv2.rectangle(img, (left, top), (right - 1, bottom - 1), TRACK, -1)
    cv2.rectangle(img, (bar_left, top), (bar_left + bar_w - 1, bottom - 1), bar_color, -1)
    cv2.rectangle(img, (fish_x - 4, top - 14), (fish_x + 4, bottom + 13), FISH_LINE, -1)   # sticks out both ways
    py0, px0, px1 = bottom + 37, 763, 1168
    cv2.rectangle(img, (px0, py0), (px1, py0 + 7), (25, 22, 28), -1)
    if progress > 0:
        cv2.rectangle(img, (px0, py0), (px0 + int((px1 - px0) * progress), py0 + 7), (255, 252, 255), -1)
    return img


CAVE = (70, 48, 40)              # dark cave floor, BGR (track and shake are see-through over it)


def dark_scene(w=1920, h=1080):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = CAVE
    return img


def dark_reel(img, bar_left, fish_x, bar_w=390, bar_color=(42, 47, 82), top=909):
    """The reel over a dark scene: the track is only a little darker than what is around it."""
    left, right, bottom = 571, 1349, top + 32
    cv2.rectangle(img, (left, top), (right - 1, bottom - 1), (22, 18, 16), -1)
    cv2.rectangle(img, (bar_left, top), (bar_left + bar_w - 1, bottom - 1), bar_color, -1)
    cv2.rectangle(img, (fish_x - 4, top - 14), (fish_x + 4, bottom + 13), FISH_LINE, -1)
    return img


def framed_reel(img, bar_left, fish_x, bar_w=510, progress=0.15, top=909, sparkle=True):
    """A solid, framed reel like the Astraeus Serenade's (drawn from Gabriel's F10 picture): an
    opaque dark purple track with thin light lines on top and bottom, a gold-edged purple bar with
    a soft vertical shading, a capsule fish line, and a pink progress fill inside a thin frame."""
    left, right, bottom = 570, 1350, top + 32
    cv2.rectangle(img, (left, top - 1), (right - 1, bottom), (83, 76, 70), -1)        # frame lines
    cv2.rectangle(img, (left, top), (right - 1, bottom - 1), (40, 24, 30), -1)        # solid track
    for i, y in enumerate(range(top, bottom)):                                         # shaded bar
        lift = 13 - abs(i - 15)
        cv2.line(img, (bar_left, y), (bar_left + bar_w - 1, y), (48 + lift, 25 + lift, 36 + lift), 1)
    cv2.rectangle(img, (bar_left, top - 7), (bar_left + bar_w - 1, top - 6), (137, 181, 206), -1)
    cv2.rectangle(img, (bar_left, bottom + 5), (bar_left + bar_w - 1, bottom + 6), (137, 181, 206), -1)
    if sparkle:   # a soft, glowing four-pointed glint at the bar's center, which is not the fish
        cx, cy = bar_left + bar_w // 2, (top + bottom) // 2
        glint = np.zeros_like(img)
        cv2.line(glint, (cx, top - 30), (cx, bottom + 30), (250, 235, 245), 2)
        cv2.line(glint, (cx - 40, cy), (cx + 40, cy), (250, 235, 245), 2)
        img[:] = cv2.add(img, cv2.multiply(cv2.GaussianBlur(glint, (0, 0), 3), (3, 3, 3, 0)))
    # The fish: a dark line with a thin light outline, from above the track to below it.
    cv2.rectangle(img, (fish_x - 5, top - 16), (fish_x + 5, bottom + 15), (95, 120, 140), -1)
    cv2.rectangle(img, (fish_x - 4, top - 15), (fish_x + 4, bottom + 14), (50, 30, 40), -1)
    px0, px1, py = 747, 1173, bottom + 29
    cv2.rectangle(img, (px0, py), (px1 - 1, py + 10), (223, 223, 223), -1)            # frame
    cv2.rectangle(img, (px0 - 1, py + 1), (px1, py + 9), (45, 25, 32), -1)
    if progress > 0:
        cv2.rectangle(img, (px0 - 1, py + 1), (px0 + int((px1 - px0) * progress), py + 9), (239, 109, 167), -1)
    return img


def dark_shake_button(img, cx, cy, r=62):
    cv2.circle(img, (cx, cy), r, (68, 32, 28), -1)
    cv2.circle(img, (cx, cy), r - 6, (240, 240, 240), 1)
    cv2.putText(img, "SHAKE", (cx - 48, cy + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (245, 245, 245), 2)
    return img


def power_bar(img, fill, x=1130, top=448, length=272, full_green=False):
    """The cast power bar: green outlined Perfect zone at the top, white fill rising from the bottom."""
    bottom = top + length
    if full_green:
        cv2.rectangle(img, (x, top), (x + 9, bottom - 1), (117, 255, 129), -1)
        cv2.line(img, (x - 1, top), (x - 1, bottom - 1), (0, 0, 0), 1)
        cv2.line(img, (x + 10, top), (x + 10, bottom - 1), (0, 0, 0), 1)
        cv2.line(img, (x - 1, bottom), (x + 10, bottom), (0, 0, 0), 1)
        return img
    cv2.rectangle(img, (x, top), (x + 9, bottom - 1), (25, 22, 24), -1)
    cv2.rectangle(img, (x, top), (x + 11, top + 4), (90, 160, 70), -1)
    cv2.rectangle(img, (x, top), (x, top + 10), (90, 160, 70), -1)
    cv2.rectangle(img, (x + 11, top), (x + 11, top + 10), (90, 160, 70), -1)
    cv2.line(img, (x + 10, top + 12), (x + 10, bottom - 1), (0, 0, 0), 1)
    cv2.line(img, (x - 1, top + 12), (x - 1, bottom - 1), (0, 0, 0), 1)
    cv2.line(img, (x - 1, bottom), (x + 10, bottom), (0, 0, 0), 1)
    h = int(length * fill)
    if h > 0:
        cv2.rectangle(img, (x, bottom - h), (x + 9, bottom - 1), (245, 250, 250), -1)
    return img


def styled_reel(img, style, bar_left=700, bar_w=260, fish_x=None, top=909):
    """The reel over any scene, with the see-through track and a bar in one of many rod styles."""
    left, right, h = 571, 1349, 32
    roi = img[top:top + h, left:right].astype(np.float32)
    img[top:top + h, left:right] = (roi * 0.28 + 4).astype(np.uint8)
    b = img[top:top + h, bar_left:bar_left + bar_w]
    if style == "two_tone":                     # e.g. a purple and gold bar
        b[:, :bar_w // 2] = (110, 30, 80)
        b[:, bar_w // 2:] = (40, 170, 220)
    elif style == "dark_purple":
        b[:] = (70, 20, 50)
        cv2.rectangle(img, (bar_left, top), (bar_left + bar_w - 1, top + h - 1), (60, 190, 230), 2)
    elif style == "gradient":
        for i in range(bar_w):
            b[:, i] = (int(255 * i / bar_w), 80, int(255 - 255 * i / bar_w))
    elif style == "stripes":
        for i in range(bar_w):
            b[:, i] = (230, 230, 230) if (i // 10) % 2 else (40, 120, 220)
    elif style == "glass":
        b[:] = (b.astype(np.float32) * 0.4 + np.array((200, 160, 90)) * 0.6).astype(np.uint8)
    else:
        b[:] = style
    fx = bar_left + bar_w // 2 + 20 if fish_x is None else fish_x
    cv2.rectangle(img, (fx - 4, top - 14), (fx + 4, top + h + 13), FISH_LINE, -1)
    return img


PALE_TEAL = (191, 187, 142)      # BGR of a pale gray-teal fish name (Crackfin Minnow)


def hotbar(img, slots=9):
    """The hotbar along the bottom: dark see-through slots with a thin light frame, 68.9 px apart."""
    left = img.shape[1] / 2 - 0.4 - slots / 2 * 68.9
    for i in range(slots):
        x0, x1 = int(round(left + i * 68.9)) + 1, int(round(left + (i + 1) * 68.9)) - 1
        slot = img[1010:1078, x0:x1]
        slot[:] = (slot * 0.35).astype(np.uint8)
        cv2.rectangle(img, (x0, 1010), (x1, 1077), (150, 150, 150), 1)
        cv2.putText(img, "Item", (x0 + 14, 1045), cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1)


def catch_message(img, name="Christmas Tree Trout", color=(201, 91, 79)):
    """ "You just caught a <name> at 2.3kg!" in white with the name in blue, under the middle."""
    y = 875
    for text, x, fill, width in (("You just caught a", 620, (250, 250, 250), 2), (name, 900, color, 3)):
        for dx in (-2, 0, 2):            # the game's dark outline around every letter
            for dy in (-2, 0, 2):
                cv2.putText(img, text, (x + dx, y + dy), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), width)
        cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, fill, width)
    return img


def waraxe_reels(img, left=(196, 600), right=(196, 600), progress=(0.2, 0.2), top=908, sides=(True, True)):
    """Bellona's Waraxe: two reels side by side (tracks x 142-920 and 1000-1776 at 1920 wide), each with
    a white bar, a fish line and a progress bar drawn as a fading grey outline with a white fill.
    left/right: (bar left, fish x) measured from that track's left end. sides: which reels to draw
    (each closes on its own once it is reeled in)."""
    bottom = top + 31
    for (bar, fish), fill, t0, shown in zip((left, right), progress, (142, 1000), sides):
        if not shown:
            continue
        cv2.rectangle(img, (t0, top), (t0 + 777, bottom - 1), (8, 6, 7), -1)
        cv2.rectangle(img, (t0 + bar, top), (t0 + bar + 386, bottom - 1), WHITE, -1)
        cv2.rectangle(img, (t0 + fish - 4, top - 14), (t0 + fish + 4, bottom + 13), FISH_LINE, -1)
        px0, px1, py = t0 + 180, t0 + 598, bottom + 38
        cv2.rectangle(img, (px0, py), (px1, py + 9), (6, 6, 6), -1)
        cv2.line(img, (px0, py), (px1, py), (82, 82, 82), 1)
        cv2.line(img, (px0, py + 9), (px1, py + 9), (82, 82, 82), 1)
        if fill > 0:
            cv2.rectangle(img, (px0, py + 1), (px0 + int((px1 - px0) * fill), py + 8), (255, 255, 255), -1)
    return img


def castbound_scene(w=1920, h=1080):
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (155, 160, 169)                     # light grey-brown stone
    return img


def castbound_see_through_scene(w=1920, h=1080, glow_right=0):
    """Castbound over bright scenery (Gabriel's Dec 18 pictures): blue water, with a yellow and cyan
    glow on the left of the reel up to x glow_right."""
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = (190, 160, 150)                     # light blue-grey water
    if glow_right:
        img[700:1080, 300:glow_right] = (90, 250, 255)       # yellow
        img[700:900, glow_right - 60:glow_right] = (250, 245, 140)   # cyan edge
    return img


def castbound_see_through_reel(img, bar_left, fish_x, bar_w=175, on_fish=False):
    """Castbound as it looked on Dec 18: a see-through purple-grey track (it turns olive over the
    yellow glow, bluer over blue), your bar in a light frame whose 3 px end lines show, dark grey with
    a pink diamond off the fish or a rainbow running top to bottom on it, and a violet sword with a
    pale outline that sticks far out above the track."""
    top, bottom, left, right = 909, 940, 572, 1348
    tint = np.array((107, 69, 86), np.float32)            # #56456B
    under = img[top:bottom, left:right].astype(np.float32)
    img[top:bottom, left:right] = np.clip(0.55 * tint + 0.45 * under * 0.55, 0, 255).astype(np.uint8)
    img[top - 1, left:right] = img[bottom, left:right] = (230, 225, 225)     # the track's light frame
    b0, b1 = bar_left, bar_left + bar_w
    img[top - 5:top, b0:b1] = img[bottom:bottom + 4, b0:b1] = (200, 200, 205)   # frame sticks out
    if on_fish:
        for i, y in enumerate(range(top - 5, bottom + 4)):   # yellow -> green -> cyan -> blue
            hue = int(28 + 80 * i / (bottom + 4 - top + 5))
            img[y, b0:b1] = cv2.cvtColor(np.uint8([[[hue, 150, 250]]]), cv2.COLOR_HSV2BGR)[0, 0]
    else:
        img[top:bottom, b0:b1] = (img[top:bottom, b0:b1].astype(np.float32) * 0.25 + 35).astype(np.uint8)
        cx = (b0 + b1) // 2
        cv2.fillConvexPoly(img, np.array([[cx, top + 4], [cx + 11, top + 15], [cx, bottom - 4], [cx - 11, top + 15]]),
                           (240, 104, 239))
    for x in (b0, b1 - 3):                                   # the frame's end lines
        img[top - 5:bottom + 4, x:x + 3] = np.clip(img[top - 5:bottom + 4, x:x + 3].astype(np.int16) + 60,
                                                   0, 255).astype(np.uint8)
    cv2.rectangle(img, (fish_x - 22, top - 130), (fish_x + 22, bottom + 20), (225, 190, 200), -1)   # outline
    cv2.rectangle(img, (fish_x - 17, top - 125), (fish_x + 17, bottom + 15), (170, 22, 90), -1)
    return img


def castbound_reel(img, bar_left, fish_x, bar_w=405, failing=False, progress=0.14):
    """Castbound: a light purple-grey track, a rainbow bar in a light frame (dark grey with a pink
    diamond while failing), a big violet sword for the fish, a gradient progress bar, and thin
    decoration rods floating around (they must be ignored)."""
    top, bottom, left, right = 909, 940, 572, 1348
    cv2.rectangle(img, (left, top), (right - 1, bottom - 1), (99, 67, 94), -1)
    cv2.rectangle(img, (bar_left - 4, top - 9), (bar_left + bar_w + 3, bottom + 6), (207, 206, 216), 2)
    if failing:
        cv2.rectangle(img, (bar_left, top), (bar_left + bar_w - 1, bottom - 1), (48, 50, 51), -1)
        cx = bar_left + bar_w // 2
        cv2.fillConvexPoly(img, np.array([[cx, top + 4], [cx + 11, top + 15], [cx, bottom - 4], [cx - 11, top + 15]]),
                           (240, 104, 239))
    else:
        for i in range(bar_w):                   # cyan -> green -> yellow
            hue = int(95 - 65 * i / bar_w)
            col = cv2.cvtColor(np.uint8([[[hue, 150, 250]]]), cv2.COLOR_HSV2BGR)[0, 0]
            img[top:bottom, bar_left + i] = col
    cv2.rectangle(img, (fish_x - 12, top - 90), (fish_x + 12, bottom + 15), (170, 22, 90), -1)
    px0, px1, py = 745, 1173, 970
    img[py:py + 9, px0:px1] = (84, 103, 92)
    if progress > 0:
        fx = px0 + int((px1 - px0) * progress)
        img[py:py + 9, px0:fx] = (230, 230, 110)
    for (x0, y0, x1, y1, c) in [(300, 850, 420, 900, (60, 60, 200)), (1450, 860, 1560, 820, (40, 170, 210)),
                                (1000, 950, 1040, 1010, (30, 30, 30)), (640, 820, 700, 870, (200, 60, 180))]:
        cv2.line(img, (x0, y0), (x1, y1), c, 5)
    return img
