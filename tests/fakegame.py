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
        return img
    cv2.rectangle(img, (x, top), (x + 9, bottom - 1), (25, 22, 24), -1)
    cv2.rectangle(img, (x, top), (x + 11, top + 4), (90, 160, 70), -1)
    cv2.rectangle(img, (x, top), (x, top + 10), (90, 160, 70), -1)
    cv2.rectangle(img, (x + 11, top), (x + 11, top + 10), (90, 160, 70), -1)
    cv2.line(img, (x + 10, top + 12), (x + 10, bottom - 1), (0, 0, 0), 1)
    h = int(length * fill)
    if h > 0:
        cv2.rectangle(img, (x, bottom - h), (x + 9, bottom - 1), (245, 250, 250), -1)
    return img
