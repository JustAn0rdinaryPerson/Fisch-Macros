# Self-tuning

The goal: make a profile for each rod (with its enchants), press **Calibrate** once, then just fish. The macro keeps fine-tuning itself until the rod is dialed in.

## What it learns

| What | How it is noticed | What changes |
| --- | --- | --- |
| Overshooting the fish in the reel | The fish leaves the bar while the bar is moving away from it | Lower sensitivity, more prediction (braking) |
| Reacting too slowly | The fish leaves the bar while the bar is still catching up | Higher sensitivity |
| Twitching while on the fish | Many hold/release switches while the fish is already inside the bar | Wider dead zone |
| How the rod's bar moves | The bar's path on screen compared with the presses made, while it moves freely | How hard holding pushes, how hard letting go pulls, and how late a press shows on screen. The steering plans its presses with these, whatever the frame rate |
| Perfect cast missed | The power bar does not flash green just after letting go | Let go a little sooner or later next time, when the place where the fill stopped shows which way it was off |

Fish behave differently, so the reel values are learned separately for **calm**, **fast** and **jumpy** fish. The kind is worked out from how the fish moves in the first 0.8 seconds of the reel (its speed and how often it changes direction), so the right values are used for the rest of that reel even though the fish's name is only known after the catch.

The fish's name and weight are read from the "You just caught a ... at ...kg!" message with Windows' own text reader (Windows.Media.Ocr: on your PC, no network). They are kept per rod, together with how each fish tends to move, so later versions can tell individual fish apart during the reel.

## Safety rails

- Learned values sit on top of your settings; your settings are never overwritten.
- Each value stays within fixed limits around your setting: sensitivity and dead zone half to double, prediction -0.2 to +0.4, the moment a Perfect cast is let go at most 50 ms either way.
- Steps are small (3%, 6% or 12% with **Learning speed** Slow, Normal or Fast). A lost fish counts double.
- The best values seen so far are remembered. If the success rate falls 25 points below them for 6 reels, it goes back to them.
- **Self-tuning** can be set to **Use, but stop changing** (locked) or **Off**, and **Reset learned values** forgets everything for the rod in use.

## Calibrate

Under Fishing setup > Rod, press **Calibrate**, then click into Roblox with the rod equipped at your usual spot. It fishes **Calibration catches** fish (5 by default) with fast learning, measures the shake button, fish line and Perfect zone colors, saves those colors to the profile, and stops. It also measures how wide your reel bar is and warns if that does not match the rod and enchant picked (a sign the wrong enchant is selected).

## Where it is stored

`learned.json` in the app's data folder (`%APPDATA%\FischyMacro`), one entry per profile and rod + enchant combination, so switching rods never mixes values up. Every catch is also kept in `history.db` for the Fish by rod table.

## Still to check in game

The thresholds for overshoot, too slow and the fish kinds are first guesses from the recordings. Turn **Log level** to Debug while fishing: each reel logs the fish kind, speed, turns and mistakes it saw, which is what the next round of tuning will use.
