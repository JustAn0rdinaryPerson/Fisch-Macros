import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication([])
import test_power as t
from fisch_macro.core import catchinfo, invui, refill, relics
rd = catchinfo.Reader()
print("reader", rd.available)
def inv(img):
    return invui.Inventory(lambda r: img[r[1]:r[1] + r[3], r[0]:r[0] + r[2]], rd.words, lambda: t.WINDOW, lambda k: True, lambda x, y: True, sleep=lambda s: None)
base = [("x1101", 977, 1020, 11), ("21Kg", 980, 1069, 11), ("x2", 1053, 1020, 11), ("22.1Kg", 1045, 1069, 11), ("Enchant Relic", 960, 606, 24)]
for size in (11, 12, 13):
    for bg in (25, 60):
        img = t.painted(1920, 1080, base + [("Enchant", 960, 1038, size + 1), ("Relic", 960, 1053, size + 1), ("Glitched Big", 1029, 1038, size),
                        ("Enchant Relic", 1029, 1051, size), ("Glitched", 822, 1038, size), ("Exalted Relic", 822, 1051, size), ("Noxious", 1167, 1030, size), ("Enchant", 1167, 1044, size), ("Relic", 1167, 1058, size)],
                        np.full((1080, 1920, 3), bg, np.uint8))
        job = refill.Refiller(inv(img), 1, slot=5)
        for tile, _ in job.tiles("hotbar", refill.HOTBAR_Y, 1):
            print(size, bg, tile.col, tile.usable("enchant"), tile.usable("exalted"), [(w[0], *(round(v, 2) for v in w[1:])) for w in tile.words])
        print("  holding", job._holding(), [(w.text, w.x, w.y, w.w, w.h) for w in job.inv.words("holding")])
