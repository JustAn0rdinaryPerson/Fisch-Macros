# The Terminus run

25 boss fish reeled in a row. The normal loop fails there because it casts after every reel. `LiveEngine._terminus` only waits for a reel, plays it and waits for the next. The code for the challenge itself is in `fisch_macro/core/terminus.py`.

## What the game does (seen on two players' videos and the macro's first run)

- After the item is used the first reel shows about 1 s later. There is no cast, shake or catch message.
- After a boss the reel slides away and the next one shows about 1 s later. The hotbar stays hidden.
- The hotbar can flash up for a frame or two in the middle of a reel, so it must be back for 0.35 s to end one.
- A red bar at the top shows between two bosses, for about 1.5 s, and is gone as the next reel settles. It fills up to n/25 in a short animation, which is how the boss number is read. Its red has as much blue as green in it. An orange scene right behind it doesn't, so the two don't run together.
- At the end the hotbar is back with a green "Terminus Challenge Complete!", or a crimson "Terminus Challenge Failed." and how many bosses were beaten, "(2/25)".

## Bosses that hide the reel

The bar is found by what is not the empty track, whose look is learned during the run (`EmptyTrack`).

| Boss | What happens | What the macro does |
|---|---|---|
| Bloop Fish | A red strip under the bar drains while progress is gained and the fish moves. Empty: 40% of the progress gone, the bar thrown aside, no control for 3 s | Reads the strip. At 10% or less, with 30 to 85% progress, it lets the fish out until a tenth of the progress is gone, to refill the strip (giving up progress is what refills it, a player confirmed). After two tries in a row that don't refill it, it stops for that reel. Learns nothing from its clicks while they are locked |
| Veiled Charybdis | Whirlpools on the bar, a second pink meter that must not fill | Fills in the hidden end, stays off whirlpools while the fish is still in the bar, backs off the fish from 70% to 40% |
| Photic Terrosunder | Sand over everything, bar bitten in half | Looks for the step at each end of the bar, a bar's width (or half) apart |
| Styx Angler, Olympian Devil | The bar glows pink (small) or green (big) | Takes any color that isn't the track's |
| Skolopendra | Black screen with thin outlines, one half glows red | Follows the outline and keeps the bar on the black half |

## Getting ready for each boss

`fisch_macro/core/terminusbosses.py` has a profile for each of the 25 bosses: what its attack leaves of the bar, from which progress on, how long it then rests, and what else it does. The numbers come from the official wiki and from recordings. `Run.profile` is the one of the boss on the line. It is known by the counter before the first reel starts. While the number is only counted on, not read, nothing is ruled out.

| What the boss does | What the macro does with it |
|---|---|
| Shrinks the bar | A harpoon mark or a dodge may pull the bar off the fish only as far as the smaller bar would still have it, unless the boss just struck and is resting. The known smaller size is taken after two frames instead of being rebuilt to the usual one |
| Freezes the bar (Frostwyrm) | Steers with a fifth of the usual bar strength for 3.1 s after a hit, as long as the bar's path fits that better than the usual one |
| Whips the bar half as big (Skeletal Leviathan) | For those 3 s the clicks also move it only 0.43 as fast (measured), so it is steered like that while it is small |
| Turns the progress around (Skeletal Leviathan) | The dark red progress bar is read. The macro stays on the fish: that costs 2.4% a second, the fish outside costs 12% |
| Progress pulse (Colossal Ethereal Dragon) | Full is not taken for caught during the pulse |
| Takes most of the progress | Never taken for a new reel: in a run the next reel comes after a second of nothing |
| Throws the bar aside (Bloop Fish, Elder Mossjaw, Ancient Kraken, Ancestral Abaia, Olympian Devil) | The game decides for the button then and goes on with that until the button changes again, so holding on or staying off it does nothing. When the bar goes against the button for a moment, or rests on the wrong end of the track, the button is clicked once more, until the bar answers (`terminus.Grip`) |
| Red swords (Legionnaire Lamprey, Olympian Devil) | A sword stands on the track for up to a second before it strikes. The bar leaves it if the fish can stay inside |
| Other warnings (Wyvern, the Olympus bosses) | Things that show before a hit are noted under the boss's name (`BossBook`). From two hits on, that boss's own warnings are dodged. Those of other bosses are not |
| Sand, black screen, whirlpools | Only looked for on the bosses that have them |

The second run was lost at boss 15, the Skeletal Leviathan: the fish was in the bar for only about half of the time after its whips. In a simulation on that fight's fish movements it is 46% as it was played, 59% when the smaller size is known, and 60% when the slower bar is known too.

The steering brakes earlier in a Terminus run than on other fish (`terminus.CALM`), except while the bar is slowed. That costs more clicks (about 4.7 a second instead of 3.2), but in a simulation on the fish movements of 11 recorded reels the fish is out of the bar 5% of the time instead of 6.5%. The third run was lost at boss 13, the Colossus Reef Titan: a rampage 2 s into the reel left 9% progress, then the bar swung past the fish for 0.6 s, and bounced off the end of the track just as it had it back. The steering now knows, with every rod, that the bar bounces off an end with 0.55 of its speed (measured with the Halibut Harpoon).

In a run the bar is steered until the reel is gone, also at 98 to 100% progress. The ordinary loop lets go there, so that no click casts again. Bosses were often not caught yet at 98%. In the third, fourth and sixth run the bar was let go then, the fish got out, and the progress slipped back to about 90% several times. The Bloop Fish and the Awakened Omnithal struck in that time too, and were down to 44% and 53%.

The sixth run was lost at boss 15 again: the second whip left 23%, the small, slow bar needed 1.3 s to the fish, bounced off the end of the track and lost it again by a few pixels until the progress was gone. A slowed bar now brakes before the end when it would come back too far. Over many simulated whips that changes next to nothing (the fish is inside for 50 to 61% of them either way); most of the loss is the whip itself.

The seventh, eighth and ninth run (one version later) were lost at boss 15, 14 and 16. The Ancestral Abaia, seen live for the first time, takes about a tenth of the progress, throws the bar to one side, and makes the bar smaller by an eighth of its usual size about every 6 s. After its last throw the bar stood at the right end for 4.5 s, although the button was let go: progress went from 50% to nothing. After its two throws to the left the bar only came back once the button was pressed anew. The Ancient Kraken threw the bar 1.7 s into the reel, with 20% progress, and it never came back either. That is what `terminus.Grip` is for; it is tested on a simulated throw, not in the game yet.

In a simulation on recorded fish movements, knowing about the freeze keeps the Frostwyrm in the bar for 87% of it instead of 83%.

## Not known yet

- Whether the steering is good enough for a full clear. The first run was lost at boss 3: while a boss effect was on, the steering took the bar's speed as 0 and swung it past the fish (18.8 s outside the bar in one 61 s reel). With that fixed the same fish movements are followed in a simulation, not yet in the game.
- How the bosses after the Ancestral Abaia behave under the macro. Those were only seen on videos.
- Whether the challenge has a time limit. The second run ended about 10 minutes in, but the two after it were lost after 7 and 5 minutes with the progress at zero, so nothing points to one.
- Marked attacks (`terminus.marks`, `terminus.harp`) are read for the bosses that make them (19 to 23 and 25). Times and sizes were measured on one video, two or three attacks of each kind:

  | Attack | What shows where it lands | Lands after |
  | --- | --- | --- |
  | Trident | blue patch on the track | 1.5 s |
  | Spear | orange patch on the track | 1.5 s |
  | Lightning | grey band with a yellow core on the track | 1.4 s |
  | Beam | two thin purple lines above the track | 1.1 s |
  | Harp | golden harp far above the reel | 1.0 s |

  The bar leaves the marked spot with the fish still in it if it can. Otherwise it lets go of the fish only when the hit costs more than that (`Run._worth_it`; the costs are rough). A spear is never worth it.
- No reader yet: the blue orbs, the wave of the Tidecrasher Archon, arrows from the side, and being pulled to one side. They are only dodged if learned.
