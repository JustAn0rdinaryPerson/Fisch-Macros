# Your own Discord bot

Fischy Macro can run your own Discord bot. It sets up a **Fischy Macro** section in a server you own, with
a channel for everything the macro tracks, keeps a live total of what your fish are worth, and answers
questions about your fishing.

The bot runs inside the app while it is open: there is nothing to host. Your server, its channels and the
bot's token are only ever stored on your PC (`%APPDATA%\FischyMacro\discord_bot.json`, with the token
encrypted by your Windows account). None of it is in this repository or in `settings.toml`, so sharing a
profile never shares your bot.

## Set it up (about 3 minutes)

1. **Make a server** in Discord if you don't have one for this yet (the **+** at the bottom of your server
   list > Create My Own). You need to own it, or have Manage Server in it.
2. **Make the bot.** Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign
   in. Press **New Application**, give it a name (for example "Fischy Bot") and create it.
3. Open **Bot** on the left and press **Reset Token**, then **Copy**. This token is the bot's password: never
   paste it anywhere except the app, and never share it. (You don't need to turn on any "Privileged Gateway
   Intents": the bot asks for none.)
4. In Fischy Macro open the **Discord** page, paste the token and press **Save**. Your browser opens the
   invite page.
5. On the invite page pick your server and press **Authorize**. The bot only asks for three permissions:
   View Channels, Send Messages and Manage Channels (to make its channels).
6. Back in the app press **Find my servers**, pick your server and press **Set up my server**.

That's it. The status line shows **Online as ...** once the bot is connected. You can press **Set up my
server** again any time: it only adds what's missing and never changes or deletes anything else in your
server.

## The channels

| Channel | What goes there |
| --- | --- |
| #ask-the-bot | Where you ask the bot things (commands below) |
| #macro-status | Started, paused, resumed, stopped and why |
| #event-alerts | Server events spotted on screen (turn them on and pick events on the **Alerts** page) |
| #catches | Every fish landed: name, weight, rarity and what it sells for |
| #rare-catches | Legendary and rarer fish, mutated fish, and catches worth more than **Rare catch value** |
| #lost-fish | Fish that got away and shakes that timed out, with the reason |
| #fish-worth | One message, kept up to date, with the total value of everything caught this run |
| #hourly-report | Each hour while fishing: catches, value earned and catch rate |
| #session-summary | A full report when a session ends |
| #goals-and-streaks | Session goals reached and new best streaks |
| #logs | The log's warnings and errors, a few at a time |
| #app-updates | New versions of Fischy Macro |

Turn any of them off under **What the bot posts** on the Discord page. Demo (test mode) sessions are left out
unless you turn on **Include demo sessions**.

## Asking the bot

Type these in #ask-the-bot (they work in any channel of your server):

- `/stats`: how the current session is going
- `/worth`: what this run is worth and the most valuable catches
- `/today`: today's catches and their value
- `/best`: your most valuable and heaviest fish ever
- `/fish name`: one fish: times caught, heaviest, price
- `/price fish kg mutations`: what a fish sells for, for example `/price Megalodon 60000 Shiny`
- `/sessions`: your recent sessions
- `/rods`: catch rate with each rod
- `/lost`: why fish got away this session
- `/ask question`: anything in plain words, like "how much have I made today?" or "what's a Shiny Grey Carp
  at 5.8 kg worth?"

By default only the server's owner gets answers. Turn off **Only the server owner can ask** to let everyone
in your server use it. The answers are worked out on your PC from your own stats; nothing is sent to any AI
service.

## How fish values are worked out

Prices come from the official Fisch Wiki ([fischipedia.org](https://fischipedia.org)): each fish's base weight
and the value at that weight, and every mutation's multiplier (`fisch_macro/data/fish.json` and
`mutations.json`). Following the wiki's rule, a fish's value is its price per kg times its weight, rounded up,
then times its mutation and attributes (Shiny, Sparkling...), rounded up again. The name and weight come from
the "You just caught a ..." message, so a catch whose name or weight couldn't be read isn't counted (the
totals say how many). Values are merchant prices before event or weather boosts.

To refresh the prices after a game update, edit `tools/wiki-data/fish.psv` and `tools/wiki-data/mutations.psv` and run
`python tools/import_wiki_data.py fish`.

## Security

- The app only ever talks to Discord's own addresses (`discord.com/api` and `gateway.discord.gg`), over
  HTTPS with certificates checked and redirects refused.
- The bot asks Discord for no intents: it never sees your server's messages or members, only the commands
  typed to it.
- Messages never ping anyone, and text read off the screen is shown exactly as written (no links or
  formatting).
- **Remove bot from this app** on the Discord page deletes the token and setup from your PC. To shut the bot
  down for good, also delete the application in the Developer Portal, or press Reset Token there.
