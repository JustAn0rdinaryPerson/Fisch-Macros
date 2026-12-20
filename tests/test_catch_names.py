"""Reading caught fish's names and mutations, as the game shows them since its catch reveal (Dec 2026)."""
import time

import cv2
import numpy as np
from fisch_macro.core import catchinfo, worth


# What Windows OCR made of real catch messages in Gabriel's log on 2026-12-17.
def test_misread_names_are_fixed_against_the_wiki_names():
    cases = {
        "Crystäl Corydoras": ([], "Crystal Corydoras"),
        "cyStal Corydoras": ([], "Crystal Corydoras"),
        "Gystä'l Corydoras": ([], "Crystal Corydoras"),
        "Diamomdbiscus": ([], "Diamond Discus"),
        "Diamondjscus": ([], "Diamond Discus"),
        "Quartzfin Queäfish": ([], "Quartzfin Queenfish"),
        "Pearl-Platéd Pleco": ([], "Pearl-Plated Pleco"),
        "Prismlze Quartzfin Queenfish": (["Prismize"], "Quartzfin Queenfish"),
        "Mosaic Prismatit Parrotfish": (["Mosaic"], "Prismatic Parrotfish"),
        "Big Albino crßYCorydoras": (["Albino"], "Crystal Corydoras"),
        "Big Negative Quartzfin Queenfish": (["Negative"], "Quartzfin Queenfish"),
    }
    for read, (muts, fish) in cases.items():
        hit = worth.identify(read)
        assert hit is not None, read
        assert (hit[0], hit[1].name) == (muts, fish), read
    assert worth.identify("Not A Fish") is None
    assert worth.identify("Christmas Tree Trout") is None       # not a fish on the wiki list: left alone


def test_misread_names_get_a_value():
    p = worth.price("Prismlze Quartzfin Queenfish", 32.4)
    assert p.fish and p.mutations == ["Prismize"] and p.value
    assert worth.price("Big Negative Quartzfin Queenfish", 40).value      # "Big" is a size, not a mutation
    assert worth.clean_name("cyStal Corydoras") == "Crystal Corydoras"


def test_loose_reading_of_run_together_text():
    info = catchinfo.parse("SEES ey Noujustcauehta' .' +. Quartzfin Queenfishta32°4kgNl]s) cc")
    assert info and info.kg == 32.4
    assert catchinfo.clean(info).name == "Quartzfin Queenfish"
    info = catchinfo.parse("evOUurUStcaught a Christmas Tree Trout.at2.3kels(1/ 15)")
    assert (info.name, info.kg) == ("Christmas Tree Trout", 2.3)
    assert catchinfo.parse("Received x3 Shrimp!") is None


def test_reveal_gives_the_mutation_and_fish():
    assert catchinfo.parse_reveal("Good!\nPrismize\nA Pearl-Plated Pleco!") == ["Prismize Pearl-Plated Pleco"]
    assert catchinfo.parse_reveal("+90xp\na 1551\nA Quartzfin Queenfish! i") == ["Quartzfin Queenfish"]
    assert catchinfo.parse_reveal("Good!\nFrom the Nether!") == []


def test_text_line_is_cut_out_of_a_busy_scene():
    rng = np.random.default_rng(1)
    img = rng.integers(40, 200, (200, 1200, 3), dtype=np.uint8)       # grass-like noise
    img[:, :, 1] = np.maximum(img[:, :, 1], 150)
    cv2.circle(img, (200, 40), 30, (255, 255, 255), -1)                  # a bright glow, not writing
    cv2.putText(img, "You just caught a Quartzfin Queenfish at 32.4kg! (1/8)", (250, 120),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (250, 250, 250), 2)
    line = catchinfo.text_line(img)
    assert 20 <= line.shape[0] <= 60                                   # one line, not the glow above
    white = (line.min(axis=2) >= 245).sum()
    assert white > 500                                                 # the writing is in it


class ScriptReader:
    available = True

    def __init__(self, texts):
        self.texts = texts          # [(seconds from start, text)]
        self.t0 = time.monotonic()

    def read(self, img, sep=" ", how="outline"):
        t = time.monotonic() - self.t0
        text = ""
        for at, said in self.texts:
            if t >= at:
                text = said
        if img.shape[0] > 150 and "A " in text and "caught" not in text:      # the reveal box
            return text.replace(" | ", sep)
        return text if "caught" in text else ""


class Grab:
    def grab(self, box):
        return np.zeros((box[3], box[2], 3), np.uint8)

    def close(self):
        pass


def namer(reader, stale="", window=3.0):
    return catchinfo.CatchNamer(reader, [0, 0, 1920, 1080], 1.0, stale, window, make_grabber=Grab).start()


def test_namer_skips_the_last_fishs_message_still_on_screen():
    old = "You just caught a Diamond Discus at 98.4kg! (1/3)"
    new = "You just caught a Prismize Quartzfin Queenfish at 32.4kg! (1/8)"
    stale = catchinfo.CatchInfo("Diamond Discus", 98.4).key
    n = namer(ScriptReader([(0, old), (0.6, new)]), stale)
    n._done.wait(3)
    assert (n.result.name, n.result.kg, n.result.source) == ("Prismize Quartzfin Queenfish", 32.4, "message")
    assert n.found_message


def test_namer_falls_back_to_the_reveal_without_a_weight():
    n = namer(ScriptReader([(0, "Good! | Prismize | A Pearl-Plated Pleco!")]), window=0.8)
    n._done.wait(3)
    assert (n.result.name, n.result.kg, n.result.source) == ("Prismize Pearl-Plated Pleco", None, "reveal")


def test_namer_can_be_stopped_early():
    n = namer(ScriptReader([]), window=30)
    t = time.monotonic()
    res = n.finish(wait_s=2)
    assert n.done and res.name == "" and time.monotonic() - t < 1.5


def test_stacked_extra_catch_lines_read_the_real_catch():
    # Dec 20 (rods that catch extras): several lines stack, the real catch at the bottom. The name
    # ran on across lines: "Noxious Mistletoe Mullet at 1.8 (125). just caught a Noxious".
    from fisch_macro.core.catchinfo import parse
    text = ("Extra! You just caught a Noxious Marshmallow Mahi at 2.4kg! (1/25) Duplicate! You just caught a "
            "Noxious Snowball Pufferfish at 1.1 (1/32). You just caught a Noxious Snowmackerel at 2kg! (1/225)")
    info = parse(text)
    assert info.name == "Noxious Snowmackerel" and info.kg == 2.0
