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
| Progress pulse (Colossal Ethereal Dragon) | Full is not taken for caught during the pulse |
| Takes most of the progress | Never taken for a new reel: in a run the next reel comes after a second of nothing |
| Red swords (Legionnaire Lamprey, Olympian Devil) | A sword stands on the track for up to a second before it strikes. The bar leaves it if the fish can stay inside |
| Other warnings (Wyvern, the Olympus bosses) | Things that show before a hit are noted under the boss's name (`BossBook`). From two hits on, that boss's own warnings are dodged. Those of other bosses are not |
| Sand, black screen, whirlpools | Only looked for on the bosses that have them |

In a simulation on recorded fish movements, knowing about the freeze keeps the Frostwyrm in the bar for 87% of it instead of 83%.

## Not known yet

- Whether the steering is good enough for a full clear. The first run was lost at boss 3: while a boss effect was on, the steering took the bar's speed as 0 and swung it past the fish (18.8 s outside the bar in one 61 s reel). With that fixed the same fish movements are followed in a simulation, not yet in the game.
- How the bosses after Scylla behave under the macro. Those were only seen on videos.
- What to do while the Skeletal Leviathan turns the progress around: whether the fish should be left then. The macro stays on the fish.
- Bloop Fish's meter under the bar isn't read. In the video it only lost about a fifth over the whole reel.
- Harps, orbs, tridents and beams have no reader of their own: they are only dodged once learned.
