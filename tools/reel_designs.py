"""Measures how each rod draws its reel, from the pictures on the two wikis, into
fisch_macro/data/reel_designs.json (see fisch_macro/core/reeldesign.py for what is kept and why).

Only numbers are kept: colors along the bar, the fish line, the track and the progress bar. The
pictures are not part of the repository; point this at the folder they were saved in:

    python tools/reel_designs.py "<folder with 'still pictures', 'skins', 'animated', 'fandom' and 'in game'>"

PARTS says where the reel's parts are in each picture (px in the picture): the track's left and
right end and middle row, the bar's left and right end, and the middle of the fish line. They were
marked by hand (a round tip is left out: the track shows beside it) and checked by drawing them over the pictures. The official wiki's pictures (Fischipedia)
come first; FANDOM lists the reels only the Fandom wiki shows, or shows better, and GAME those only our
own screenshots show. The wikis show most reels at their
1920x1080 size; the few smaller pictures are scaled up to it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fisch_macro.core import reeldesign as rd  # noqa: E402

PARTS = {
    "Apollo's Sunshot": (108, 885, 112, 340, 645, 496),
    "Astraeus Serenade": (181, 959, 164, 335, 806, 570),
    "Axe of Rhoads": (-110, 657, 121, 66, 503, 358),
    "Beach Ball Rod": (37, 820, 81, 293, 565, 429),
    "Blade Of Glorp": (117, 895, 83, 370, 641, 506),
    "Castbound": (274, 1050, 149, 490, 834, 662),
    "Cerebra": (140, 916, 135, 329, 726, 528),
    "Cheeto Rod": (29, 649, 63, 272, 407, 339),
    "Chrysalis": (158, 934, 80, 425, 668, 546),
    "Creamsicle Rod": (35, 657, 64, 226, 448, 346),
    "Crowbar": (101, 722, 34, 268, 556, 412),
    "Darkheart": (30, 652, 74, 278, 404, 341),
    "Duskwire": (87, 863, 82, 436, 514, 475),
    "Eardrum": (147, 923, 94, 299, 770, 535),
    "Experimental Rod": (38, 827, 93, 268, 597, 432),
    "Fabulous Rod": (112, 890, 86, 385, 617, 501),
    "Halibut Harpoon": (37, 879, 89, 285, 631, 458),
    "Lemonade Serenade": (21, 793, 105, 212, 605, 407),
    "Maelstrom": (109, 887, 208, 333, 647, 498),
    "Masterline Rod": (151, 775, 84, 321, 605, 463),
    "MiguRod": (22, 798, 96, 255, 565, 410),
    "Nates Blade": (68, 848, 154, 341, 576, 458),
    "Nevermoor": (65, 838, 75, 289, 614, 452),
    "Nico's Yarncaster": (154, 931, 86, 382, 704, 543),
    "NilCaster": (72, 843, 85, 329, 587, 458),
    "Noctone": (124, 891, 123, 295, 721, 508),
    "Onirifalx": (164, 940, 87, 348, 756, 552),
    "Polaris Serenade": (34, 811, 80, 152, 694, 423),
    "Pool Noodle Rod": (38, 815, 82, 291, 563, 427),
    "Poseidon's Lance": (84, 862, 81, 357, 589, 473),
    "Rainbow Cluster Rod": (167, 943, 95, 432, 677, 555),
    "Remembrance": (8, 1045, 107, 424, 633, 527),
    "Sanguine Spire": (100, 876, 87, 318, 659, 488),
    "Silly Fun Happy Rod": (89, 866, 77, 366, 590, 477),
    "Snowman Rod": (46, 826, 123, 258, 603, 436),
    "Sword of Darkness": (107, 883, 88, 439, 551, 495),
    "Thalassar's Ruin": (84, 862, 82, 429, 516, 473),
    "Wingripper": (110, 887, 80, 290, 707, 498),
    "Bellona's Waraxe - ABYSSAL GODSEEKER": (36, 815, 88, 232, 619, 426),
    "Black Fairy - Bitter Bass": (66, 842, 221, 302, 606, 454),
    "Crew Rod - Blackout Crusher": (117, 891, 104, 422, 589, 504),
    "Lemonade Serenade - Bananade Serenade": (56, 843, 175, 236, 662, 449),
    "Lemonade Serenade - Berrynade Serenade": (44, 807, 122, 213, 640, 426),
    "Lemonade Serenade - Blueberry Serenade": (31, 798, 143, 220, 608, 414),
    "Masterline Rod - AntiMatter": (121, 890, 160, 300, 710, 506),
    "Olympian Godbreaker - Amouria": (186, 970, 172, 386, 769, 578),
    "Olympian Godbreaker - Angel's Minigame": (198, 979, 212, 397, 780, 588),
    "Tryhard Rod": (30, 768, 232, 350, 446, 398),
    "Lullaby": (42, 1036, 391, 235, 843, 539),
}

# Reels from the Fandom wiki: mostly cut out of a game screen, so the scene shows around them.
FANDOM = {
    "Doomsekkar Rod": (107, 1063, 157.5, 394, 776, 585.5),
    "Doomsekkar Rod - first art": (27, 674, 71, 206, 478, 350.5),
    "Eldritch Rod": (54, 700, 57.5, 133, 386, 380.5),
    "Frostbane Rod": (45, 758, 112, 277, 526, 401.5),
    "Lemonade Serenade - Berrynade Serenade": (80, 1466, 198, 470, 1075, 773),
    "Lemonade Serenade - Lavender Serenade": (77, 855, 92, 315, 616, 465.5),
    "Lemonade Serenade - Limeade Serenade": (154, 929, 192, 346, 732, 541),
    "Sword of Light": (20, 796, 81, 258, 558, 408),
    "Verdant Oath": (33, 809, 135, 339, 502, 420.5),
    "Verdant Oath - split bar": (33, 809, 135, 339, 502, 420.5),
    "Webweaver Rod": (85, 861, 137, 339, 592, 474),
}

# Reels neither wiki shows (rightly), cut out of our own screenshots.
GAME = {
    "Black Fairy": (157, 933, 201.5, 187, 579, 343.5),
    "Boglin Branch": (92, 868, 164.5, 360, 596, 479),
    "Chasm-Stalker": (92, 868, 164, 227, 731, 480),
    # The wiki shows the Requiem much darker than the game draws it.
    "Requiem": (70, 846, 125.5, 211, 537, 398.5),
    "Requiem - fish outside": (92, 868, 143.5, 253, 578, 757.5),
}
# Reels cut out of showcase videos (1920 px wide, "in game/<rod>/<picture>.jpg"), where every track runs from
# VIDEO_TRACK's left to its right: the picture, its track's middle row, the bar's left and right end and the
# middle of the fish line, and where the progress bar's fill ends.
VIDEO_TRACK = (572, 1348)
VIDEO = {
    "Santa's Wishkeeper": ("holding, 7 presents above squeezed bar", (920, 722, 1062, 828), 1033),
    "Cupid's Bow": ("progress near full, fish line right of heart", (924, 1024, 1241, 1065), 1146),
    "Evil Pitchfork": ("fish line left end of bar", (924, 776, 982, 819), 906),
    "Fangsplitter": ("progress near full", (921, 830, 1272, 1039), 1145),
    "Hammyshork": ("fish line in bar", (924, 832, 1166, 925), 1040),
    "Liberty-Line": ("fish line left", (924, 893, 1191, 1029), 1075),
    "Meteoric Rod": ("bar and fish right", (924, 1070, 1345, 1120), 956),
    "Milk Rod": ("orange fish right of middle", (928, 761, 1243, 1072), 907),
    "Noiseform": ("plain reel", (924, 880, 1112, 1066), 982),
    "Dutchman's Rod": ("narrow green walls on both ends", (924, 817, 1182, 1086), 953),
    "Luminescent Oath": ("bar pale blue, shrinking", (928, 763, 1077, 978), 884),
    "Nutcracker Caster - over the fish": ("nutcracker over the bar", (877, 967, 1277, 1217), 952),
    "Floatie Rod": ("reel floating up, progress half", (788, 784, 1056, 954), 958),
    "D.R.E.D.": ("red light lit, white fish near left", (924, 573, 1013, 703), 1147),
    "Nutcracker Caster - over the fish, outside": ("nutcracker winds up for the bite", (877, 599, 909, 1215), 916),
    # The same reels with the fish outside the bar, or the bar in another color.
    "Cupid's Bow - fish on cream": ("charging, HOLD TO CHARGE text", (924, 904, 1121, 1072), 936),
    "Cupid's Bow - fish outside": ("fish outside, bar goes see-through green", (924, 1039, 1256, 1262), 1066),
    "Evil Pitchfork - fish outside": ("fish outside right, olive bar, red slash", (924, 790, 995, 1022), 1010),
    "Evil Pitchfork - blue bar": ("frozen fish, bar turns blue", (924, 860, 1065, 945), 1164),
    "Luminescent Oath - deep blue": ("bar deep blue, small", (928, 957, 1117, 988), 1002),
    "Noiseform - fish outside": ("yellow arrow falls", (924, 580, 810, 876), 987),
    # The second group.
    "Oppressor": ("beam crossing the track", (924, 785, 1117, 992), 1027),
    "Part": ("bar fills the track 2", (924, 572, 1348, 985), 1039),
    "Pinion's Aria": ("fish inside 2", (927, 736, 1069, 927), 899),
    "Pinion's Aria - fish outside": ("note over the bar", (927, 971, 1265, 791), 907),
    "Random Rod": ("reel 2", (924, 777, 1309, 1020), 1111),
    "Record Breaker": ("record spinning 2", (924, 908, 1348, 967), 962),
    "Record Breaker - fish outside": ("reel 2", (924, 572, 1016, 1074), 923),
    "Rod of the Singularity": ("fish inside right side", (935, 823, 1125, 1085), 1132),
    "Rod of the Singularity - fish outside": ("fish just off the bar", (935, 599, 902, 909), 876),
    "Rod of the Singularity - bright, fish outside": ("fish outside", (924, 592, 893, 959), 821),
    "Sand Castle Caster": ("fish just outside right", (924, 830, 1173, 1264), 898),
    "Sand Castle Caster - fish inside": ("fish inside", (924, 544, 888, 700), 856),
    "Sand Castle Caster - castle": ("sand castle freezes the fish, progress high", (924, 861, 1205, 1040), 1051),
    "Soulseamed Felina": ("whole reel 2", (925, 621, 860, 858), 927),
    "Soulseamed Felina - over the needle": ("whole reel 3", (925, 840, 1080, 960), 826),
    "Stellarwave Melody": ("plain, signs above the track", (940, 527, 1395, 960), 762),
    "Tiki Rod": ("fish inside left", (924, 658, 934, 795), 1036),
    "Xorcist": ("bar brighter, fish outside", (796, 1009, 1280, 1095), 1167),
    "Xorcist - orange fish": ("reel 2", (796, 838, 1107, 972), 837),
}
# Reels drawn bigger than the others: their track's left and right end in the video.
BIG = {"Stellarwave Melody": (480, 1440), "Xorcist": (480, 1440), "Xorcist - orange fish": (480, 1440)}
# How far each side of the fish line something on it hides the bar, and how far a reel rises up the screen (px).
COVER = {"Nutcracker Caster - over the fish": 42, "Nutcracker Caster - over the fish, outside": 42,
         "Sand Castle Caster - castle": 42}
FLOATS = {"Floatie Rod": 440}
# The top row of the track on screen where a reel rests somewhere else than the others do.
REST = {"Stellarwave Melody": 921}
# The second fish line of a reel with two (its middle in the same picture).
SECOND_FISH = {"D.R.E.D.": 998}
# Where a reel starts with the fish line on top of a symbol: another picture of it, with the two apart
# (its track's left and right end and middle row, and the middle of the fish line).
FISH_FROM = {
    "Boglin Branch": ("Boglin Branch (2)", (92, 868, 164.5), 718),
    "Chasm-Stalker": ("Chasm-Stalker (2)", (92, 868, 164), 355.5),
}
# A fill whose colors are better seen on another picture, where the progress is full.
FULL_IN = {"Boglin Branch": "Boglin Branch (2)"}

# Rods the wiki only shows in motion: a frame of the clip where the reel just began.
FRAMES = {"Tryhard Rod": "Reel - 000 start.png", "Lullaby": "Prismatic Sinfonia - 000 upright.png"}

# Left to their own readers in core/vision.py; and Duskwire, whose black bar fades into the black track
# in every picture: a wrong end is worse than none.
# Bellona's Waraxe plays two reels at once, which this reader isn't for.
SKIP = {"Castbound", "Nates Blade", "Duskwire", "Bellona's Waraxe - ABYSSAL GODSEEKER"}
# Pictures where the fish line hides one end of a bar that is drawn the same from both sides.
MIRROR = {"Eldritch Rod"}
# Progress bars that aren't in the usual place (strip px: left, right, top, bottom), where the fill ends
# when it isn't found (low contrast, or outside split's range), and pictures whose fill can't be told apart.
HIGH = (247, 669, 172, 179)
BOXES = {n: HIGH for n in ("Apollo's Sunshot", "Astraeus Serenade", "Blade Of Glorp", "Maelstrom", "Tryhard Rod",
                           "Olympian Godbreaker - Amouria", "Olympian Godbreaker - Angel's Minigame")}
BOXES["Cupid's Bow"] = (246, 670, 173, 179)
BOXES["D.R.E.D."] = (246, 670, 196, 202)
BOXES["Rod of the Singularity"] = (247, 669, 173, 178)
BOXES["Soulseamed Felina"] = (247, 669, 180, 186)
BOXES["Xorcist"] = (255, 664, 182, 187)
BOXES["Webweaver Rod"] = (250, 666, 249, 254)
BOXES["Experimental Rod"] = (254, 663, 180, 185)
CUTS = {"Sword of Darkness": 320, "Wingripper": 324, "Lemonade Serenade - Lavender Serenade": 290,
        "Lemonade Serenade - Berrynade Serenade": 294, "Verdant Oath": 289, "Verdant Oath - split bar": 355,
        "Webweaver Rod": 272, "Black Fairy": 443, "Requiem": 397, "Requiem - fish outside": 435}
NO_PROGRESS = {"Lullaby", "Remembrance", "Sanguine Spire", "Eldritch Rod", "Sword of Light",
               # A gain is drawn in other colors at the fill's end, over changing scenes: read with these
               # colors, the fill came out nearly empty or not at all. The usual reader reads both right.
               "Santa's Wishkeeper", "Milk Rod"}
SYMBOL = {"Boglin Branch", "Soulseamed Felina", "Soulseamed Felina - over the needle"}       # a big mark in the middle of the bar, kept as part of its colors
OPAQUE = 140          # drawn this bright over the wiki's black, a track mostly hides the scene
GLASS = {"Lemonade Serenade", "Cerebra"}       # bright, and the scene shows through all the same
TONES = {"Sand Castle Caster"}     # an uneven bar of one color on a track of one color
THIN = {"Xorcist", "Xorcist - orange fish"}     # thin fish lines that end at the track's bottom
DARK = {"Halibut Harpoon"}         # a black fish line, on the frame's gold ornament in the only picture
LINE_HALF = 7         # px: no fish line is wider than twice this
SMOOTH = 61           # px: arrows and symbols on the bar are narrower than half of this


def strip(img: np.ndarray, parts) -> np.ndarray:
    """The picture moved and scaled so that the track sits where the reader expects it."""
    left, right, mid = parts[:3]
    s = rd.TRACK_W / (right - left)
    m = np.array([[s, 0, rd.PAD_X - left * s], [0, s, rd.PAD_TOP + rd.TRACK_H / 2 - mid * s]])
    return cv2.warpAffine(img, m, (rd.STRIP_W, rd.STRIP_H), borderMode=cv2.BORDER_REPLICATE,
                          flags=cv2.INTER_LINEAR)


def load(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if path.suffix == ".jpg" and img.shape[1] != 1920:
        img = cv2.resize(img, (1920, round(img.shape[0] * 1920 / img.shape[1])), interpolation=cv2.INTER_AREA)
    if img.shape[2] == 4:             # see-through parts: over black, like the other pictures
        a = img[:, :, 3:] / 255.0
        img = (img[:, :, :3] * a + 12 * (1 - a)).astype(np.uint8)
    return img[:, :, :3]


def smooth(cols: np.ndarray, window: int = SMOOTH) -> np.ndarray:
    """Running median along a row of colors: arrows and symbols go, a gradient stays."""
    half = min(window, len(cols) // 2 * 2 - 1) // 2
    pad = np.pad(cols, ((half, half), (0, 0)), mode="reflect")
    return np.stack([np.median(pad[i:i + 2 * half + 1], axis=0) for i in range(len(cols))])


def pick(cols: np.ndarray, n: int) -> np.ndarray:
    return cols[np.linspace(0, len(cols) - 1, n).round().astype(int)]


def hexes(cols: np.ndarray) -> list[str]:
    return ["#%02X%02X%02X" % tuple(int(round(v)) for v in c[::-1]) for c in np.clip(cols, 0, 255)]


def fish_line(img: np.ndarray, fish: int, half: int = LINE_HALF) -> tuple[list, list]:
    """The colors across the fish line at each height, and how much each column is the line's."""
    s = img.astype(np.float32)
    h = rd.FISH_HALF
    fish_cols, weights = [], []
    for y0, y1 in rd.FISH_ROWS:
        rows = np.median(s[y0:y1], axis=0)
        mine = rows[fish - h:fish + h + 1]
        side = np.median(np.concatenate([rows[fish - h - 8:fish - h], rows[fish + h + 1:fish + h + 9]]), axis=0)
        fish_cols.append(hexes(mine))
        w = np.clip((np.abs(mine - side).max(axis=1) - 12) / 30, 0, 1)
        w[np.abs(np.arange(2 * h + 1) - h) > half] = 0
        weights.append(w)
    # A column is the fish line's when it stands out at two heights or more: a symbol or a stripe of
    # the bar beside the line stands out at one.
    line = np.sort(np.stack(weights), axis=0)[1]
    weights = [[round(float(v), 2) for v in np.minimum(line, w + 0.3)] for w in weights]
    return fish_cols, weights


def measure(img: np.ndarray, a: int, z: int, fish: int, name: str, cut: int | None = None) -> dict:
    """The numbers of one picture, already in place (see strip)."""
    s = img.astype(np.float32)
    x0, x1 = rd.PAD_X, rd.PAD_X + rd.TRACK_W
    band = np.median(s[rd.BAR_ROWS[0]:rd.BAR_ROWS[1]], axis=0)
    h = rd.FISH_HALF
    bar = band[a:z].copy()
    f0, f1 = max(0, fish - h - a), min(z - a, fish + h + 1 - a)
    if 0 < f0 < f1 < len(bar):         # under the fish line: what is on both sides of it
        t = np.linspace(0, 1, f1 - f0)[:, None]
        bar[f0:f1] = bar[f0 - 1] * (1 - t) + bar[f1] * t
    if name in MIRROR:
        half = len(bar) // 2
        bar[-half:] = bar[:half][::-1]
        band[a:z] = bar
    fish_cols, weights = fish_line(img, fish, 3 if name in THIN else LINE_HALF)
    track = band[x0:x1].copy()
    track[max(0, a - 8 - x0):z + 8 - x0] = np.nan
    if np.isnan(track).all():          # a bar as wide as the track: the usual dark one is behind it
        track[:] = 24
    ok = np.flatnonzero(~np.isnan(track[:, 0]))
    track = np.stack([np.interp(np.arange(rd.TRACK_W), ok, track[ok, c]) for c in range(3)], axis=1)
    box = BOXES.get(name) or BOXES.get(name.partition(" - ")[0], rd.PROGRESS)
    px0, px1, py0, py1 = box
    prog = np.median(s[py0:py1], axis=0)[px0:px1]
    cut = cut or CUTS.get(name)
    cut = cut - px0 if cut else split(prog)
    empty = prog.copy()
    empty[:cut + 3] = prog[cut + 3]
    n = rd.END_N
    even = smooth(bar, 9 if name in SYMBOL else SMOOTH)
    texture = np.minimum(np.abs(bar - even).max(axis=1), rd.CAP).mean()
    return {"texture": round(float(texture), 1), "solid": bool(name not in GLASS and np.median(track.max(axis=1)) >= OPAQUE), "fish": fish_cols, "fish_weight": weights,
            "bar": hexes(pick(even, rd.BAR_N)), "bar_left": hexes(band[a:a + n]),
            "bar_right": hexes(band[z - n:z]), "track": hexes(pick(smooth(track), rd.TRACK_N)),
            "progress": list(box), "fill": [] if name in NO_PROGRESS else hexes(pick(prog[1:cut - 2], rd.PROGRESS_N)),
            "empty": [] if name in NO_PROGRESS else hexes(pick(empty, rd.PROGRESS_N)), "_cut": cut}


def split(prog: np.ndarray) -> int:
    """Where the fill ends in a picture of a reel that just began (13 to 24%): the sharpest step."""
    step = np.abs(prog[4:] - prog[:-4]).max(axis=1)
    lo, hi = int(0.13 * len(prog)), int(0.24 * len(prog))
    return lo + int(np.argmax(step[lo:hi])) + 2


def main(folder: Path) -> None:
    designs = []
    video = {n: (*BIG.get(n, VIDEO_TRACK), *at) for n, (_picture, at, _cut) in VIDEO.items()}
    for name, parts in {**PARTS, **FANDOM, **GAME, **video}.items():
        if name in SKIP:
            continue
        rod, _, skin = name.partition(" - ")
        path = folder / ("skins" if skin else "still pictures") / f"{name}.png"
        if name in FANDOM:
            path = folder / "fandom" / f"{name}.png"
        elif name in GAME:
            path = folder / "in game" / f"{name}.png"
        elif name in VIDEO:
            path = folder / "in game" / rod.rstrip(".") / f"{VIDEO[name][0]}.jpg"
        elif name in FRAMES:
            path = folder / "animated" / name / "key frames" / FRAMES[name]
        s = rd.TRACK_W / (parts[1] - parts[0])
        a, z, f = (int(round(rd.PAD_X + (x - parts[0]) * s)) for x in parts[3:6])
        cut = int(round((VIDEO[name][2] - parts[0]) * s + rd.PAD_X)) if name in VIDEO else None
        d = measure(strip(load(path), parts), a, z, f, name, cut)
        if name in FISH_FROM:
            other, place, x = FISH_FROM[name]
            x = int(round(rd.PAD_X + (x - place[0]) * rd.TRACK_W / (place[1] - place[0])))
            d["fish"], d["fish_weight"] = fish_line(strip(load(path.with_name(f"{other}.png")), place), x)
        if name in THIN:
            d["fish_weight"][2] = [0.0] * len(d["fish_weight"][2])
        if rod in TONES:
            d["tones"] = True
            for part in ("bar", "bar_left", "bar_right", "track"):      # one color, whatever lies on it
                d[part] = hexes(np.median(rd._bgr(d["bar" if "bar" in part else part]), axis=0)[None]) * len(d[part])
        if name in DARK:
            d["dark"] = True
        if name in COVER:
            d["cover"] = COVER[name]
        if name in FLOATS:
            d["floats"] = FLOATS[name]
        if name in BIG:
            d["size"] = round(1 / s, 3)
        if name in REST:
            d["rest"] = REST[name]
        if parts[4] - parts[3] == parts[1] - parts[0]:
            d["whole"] = True
        if name in SECOND_FISH:
            x = SECOND_FISH[name] - VIDEO_TRACK[0] + rd.PAD_X
            d["fish2"], d["fish2_weight"] = fish_line(strip(load(path), parts), x)
        if name in FULL_IN:
            full = strip(load(path.with_name(f"{FULL_IN[name]}.png")), FISH_FROM[name][1]).astype(np.float32)
            x0, x1, y0, y1 = d["progress"]
            d["fill"] = hexes(pick(np.median(full[y0:y1], axis=0)[x0 + 2:x1 - 2], rd.PROGRESS_N))
        cut = d.pop("_cut")
        print(f"{name}: fill ends at x {cut + d['progress'][0]}, solid {d['solid']}, fish weights "
              f"{[round(sum(w), 1) for w in d['fish_weight']]}")
        designs.append({"rod": rod, "skin": skin, **d})
    data = {"_about": "How each rod draws its reel: colors measured from the reel pictures on the "
                      "official wiki (Fischipedia) and the Fandom wiki, read 2026-12-23, and from our own screenshots, by tools/reel_designs.py, at 1920x1080. See "
                      "core/reeldesign.py.", "designs": designs}
    text = json.dumps(data, indent=None, separators=(",", ":"))
    rd.DATA.write_text(text.replace('{"rod"', '\n{"rod"') + "\n", encoding="utf-8")
    print(f"{len(designs)} designs written to {rd.DATA}")



if __name__ == "__main__":
    main(Path(sys.argv[1]))
