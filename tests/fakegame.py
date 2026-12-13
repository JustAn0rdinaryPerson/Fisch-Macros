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
