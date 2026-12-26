"""What each boss of the Terminus challenge does to the reel, so the macro can get ready for it.

The numbers are the ones players found (official wiki, read Dec 25 2026) and what was measured on recordings.
Progress is taken as a share of what there is; a bar's size as a share of its usual width. Bosses the wiki
says nothing about are only described by what was seen on videos."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    expect: str                          # for the status line: what is coming, in plain words
    bar: float = 1.0                     # how much of the bar its attack leaves
    above: float = 0.0                   # ... which only comes with more progress than this
    rest_s: float = 0.0                  # no new attack for this long after one
    slow: float = 0.0                    # the clicks move the bar only this much as fast after an attack ...
    slow_s: float = 0.0                  # ... for this long
    small_slow: float = 0.0              # ... and only this much as fast while its attack has the bar smaller
    red: bool = False                    # the progress bar turns dark red: progress runs backwards for 4 s
    pulse_s: float = 0.0                 # progress shoots up and is taken away again within this long
    throws: bool = False                 # it throws the bar aside and holds on to it (terminus.Grip)
    warnings: tuple[int, ...] = ()       # it warns before it strikes: learned warnings of these bosses count
    swords: bool = False                 # red swords stand on the track before they strike
    marks: tuple[str, ...] = ()          # attacks that mark their place on the track first (terminus.MARKS_S)
    sand: bool = False                   # sand covers the reel, and the bar is bitten in half
    dark: bool = False                   # black screen
    pools: bool = False                  # whirlpools on the track, and a pink meter that must not fill


OLYMPUS = (19, 20, 21, 22, 23)
PROFILES: dict[int, Profile] = {
    1: Profile("its freeze takes a fifth of the progress and slows your bar for 3 s", rest_s=5, slow=0.2, slow_s=3.1),
    2: Profile("its rampage makes your bar 30% smaller for 2 s", 0.7, rest_s=5),
    3: Profile("past half the progress it bites: bar 20% smaller for 15 s", 0.8, above=0.5),
    4: Profile("its rampage halves your bar for 3 s", 0.5, rest_s=6),
    5: Profile("its pulse adds progress, then takes more of it back", rest_s=5.5, pulse_s=3.2),
    6: Profile("quick small hits, bar a little smaller for 1 s", 0.92, rest_s=2.8),
    7: Profile("when the meter under your bar runs out, it throws the bar aside for 3 s", 0.7, throws=True),
    8: Profile("it falls onto the bar every 5 to 15 s", 0.8, warnings=(8,)),
    9: Profile("its rampage makes your bar a third smaller for 2.5 s", 0.68, rest_s=4),
    10: Profile("it staggers you: no control for 2 s", rest_s=3, throws=True),
    11: Profile("its rampage takes a third of the progress", 0.88, rest_s=7.5),
    12: Profile("past 30% progress its whip leaves a third of your bar for 5 s", 0.3, above=0.3, rest_s=4),
    13: Profile("rare rampage that takes half the progress", 0.85, rest_s=8),
    14: Profile("it throws the bar to one side for 1.4 s", rest_s=6, throws=True),
    15: Profile("past 40% progress its whip halves the bar and the progress; it can turn the progress around for 4 s",
                0.5, above=0.4, rest_s=6, small_slow=0.43, red=True),
    16: Profile("it takes a tenth of the progress and throws the bar to one side, and your bar gets smaller all the time",
                rest_s=3, throws=True),
    17: Profile("whirlpools on the track, and a pink meter that must not fill", pools=True),
    18: Profile("half a bar, and sand over the reel", sand=True),
    19: Profile("a trident from above and a whirlpool from the side", warnings=(19, 25), marks=("trident",)),
    20: Profile("a harp falls from above, then a beam of light", warnings=(20, 25), marks=("harp",)),
    21: Profile("orbs and lightning from above", warnings=(21, 25), marks=("lightning",)),
    22: Profile("red swords on the track, arrows from the side, spears from above", warnings=(22, 25), swords=True,
                marks=("spear",)),
    23: Profile("wisps make the bar bigger or smaller, and a beam strikes it", warnings=(23, 25), marks=("beam",)),
    24: Profile("the screen goes black and one half of the reel glows red", dark=True),
    25: Profile("everything the last Olympus bosses did, and it pulls the bar aside", warnings=(*OLYMPUS, 25),
                swords=True, throws=True, marks=("trident", "spear", "lightning", "beam", "harp")),
}
