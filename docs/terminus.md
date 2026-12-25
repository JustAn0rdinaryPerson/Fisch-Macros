# The Terminus run

25 boss fish reeled in a row. The normal loop fails there because it casts after every reel. `LiveEngine._terminus` only waits for a reel, plays it and waits for the next. The code for the challenge itself is in `fisch_macro/core/terminus.py`.

## What the game does (seen on two players' videos)

- After the item is used the first reel shows about 1 s later. There is no cast, shake or catch message.
- After a boss the reel slides away and the next one shows about 1 s later. The hotbar stays hidden.
- The hotbar can flash up for a frame or two in the middle of a reel, so it must be back for 0.35 s to end one.
- A red bar at the top shows as each boss arrives. It is filled to n/25, which is how the boss number is read.
- At the end the hotbar is back with a green "Terminus Challenge Complete!".

## Bosses that hide the reel

The bar is found by what is not the empty track, whose look is learned during the run (`EmptyTrack`).

| Boss | What happens | What the macro does |
|---|---|---|
| Veiled Charybdis | Whirlpools on the bar, a second pink meter that must not fill | Fills in the hidden end, stays off whirlpools while the fish is still in the bar, backs off the fish from 70% to 40% |
| Photic Terrosunder | Sand over everything, bar bitten in half | Looks for the step at each end of the bar, a bar's width (or half) apart |
| Styx Angler, Olympian Devil | The bar glows pink (small) or green (big) | Takes any color that isn't the track's |
| Skolopendra | Black screen with thin outlines, one half glows red | Follows the outline and keeps the bar on the black half |

## Not known yet

- What the screen looks like after a loss. It is taken as lost when the hotbar is back for 1.5 s without the message, when the counter starts over, or when no boss comes for 30 s. A picture is saved if debug screenshots are on.
- Whether the steering is good enough for a full clear: it was checked on single video frames and drawn pictures only.
