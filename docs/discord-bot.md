# Discord: webhooks or your own bot

Fischy Macro can post everything it tracks to your Discord server: event alerts, every catch, rare catches,
lost fish, a live total of what your fish are worth, hourly reports, session summaries, streaks, logs and
updates. There are two ways to set it up:

| | Easy way: webhooks | Full way: your own bot |
| --- | --- | --- |
| Setup | Copy a link from a channel's settings, paste it in the app | Make an app in Discord's Developer Portal, invite it, let it set up your server |
| Time | 1 minute per channel | About 10 minutes the first time |
| Posts | Everything below, to the channels you pick | Everything below, in channels it makes for you |
| Ask questions (`/stats`, `/worth`...) | No | Yes |
| You need | Manage Webhooks in the channel (any server you made has it) | Your own server (or Manage Server), a Discord account with a verified email, and 2FA on your account if the server requires it for moderators |

Your webhooks, bot token, server and channels are only ever stored on your PC (in `%APPDATA%\FischyMacro\`,
with webhooks and the token encrypted by your Windows account). None of it is in this repository or in
`settings.toml`, so sharing a profile never shares them.

## Easy way: webhooks (no bot)

1. In Discord, make the channel(s) you want. One channel for everything is fine, or one per kind of post.
2. Open a channel's settings (the gear next to its name) > **Integrations** > **Webhooks** > **New Webhook**,
   then **Copy Webhook URL**. You can rename the webhook (for example "Fischy Macro") and give it a picture.
3. In Fischy Macro open the **Discord & alerts** page. Under **Easy way**, pick what goes in that channel
   (**Everything**, or one kind like #catches or #fish-worth), paste the link and press **Save**, then
   **Send a test**.
4. Repeat for other channels if you want posts split up. Anything without its own webhook goes to the
   **Everything** one.

Treat a webhook link like a password: anyone who has it can post in that channel. If one leaks, delete the
webhook in Discord and make a new one. The **Everything** webhook is the same one older versions called the
Discord alert webhook, so if you saved one before, it's already there.

## Full way: your own bot

The bot runs inside the app, so there's nothing to host, but it's only online while Fischy Macro is open.

### What you need

- A Discord account with a **verified email** (Discord asks for this before you can make apps).
- A **server you own**, or one where you have **Manage Server**. Only someone with Manage Server can add a
  bot. To make one: the **+** at the bottom of your server list > **Create My Own**.
- If the server has **Require 2FA for moderator actions** on (Server Settings > Safety Setup), your own
  account needs **two-factor authentication** (User Settings > My Account > Enable Authenticator App).
  Otherwise Discord won't let the bot make channels. Servers you just made don't have this on.

### Steps

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in. Press
   **New Application**, give it a name (for example "Fischy Bot"), tick the box to agree to Discord's
   Developer Terms and Policy, and press **Create**.
2. Open **Bot** on the left and press **Reset Token**, then **Copy**. Discord may ask for your password or 2FA
   code first, and it only shows the token once: if you lose it, just reset it again. This token is the
   bot's password: never paste it anywhere except the app, and never share it. You don't need to turn on any
   **Privileged Gateway Intents**: the bot asks for none.
3. *Recommended*, so nobody else can add your bot to their server: open **Installation**, set **Install Link**
   to **None** and press **Save Changes**. Then go back to **Bot**, turn off **Public Bot** and press **Save
   Changes**. (Discord won't let you turn off Public Bot while an install link is set.)
4. In Fischy Macro open the **Discord & alerts** page, paste the token under **Full way** and press **Save**. Your
   browser opens the invite page.
5. On the invite page pick your server and press **Authorize**. The bot only asks for three permissions:
   View Channels, Send Messages and Manage Channels (to make its channels). If your server isn't in the list,
   you don't have Manage Server there.
6. Back in the app press **Find my servers**, pick your server and press **Set up my server**.

The status line shows **Online as ...** once the bot is connected. You can press **Set up my server** again
any time: it only adds what's missing and never changes or deletes anything else in your server.

### If something goes wrong

- **"The bot token is wrong or was reset"**: press Reset Token in the portal and paste the new one.
- **"requires two-factor authentication"**: see *What you need* above.
- **"The bot isn't allowed to do that"**: press **Invite to my server** again and authorize it, or check its
  role still has Manage Channels and Send Messages.
- **No servers found**: the bot hasn't been invited yet (step 5).
- You can use both ways at once: anything the bot covers goes through the bot, the rest through webhooks.

## The channels

| Channel | What goes there |
| --- | --- |
| #ask-the-bot | Where you ask the bot things (commands below) |
| #macro-status | Started, paused, resumed, stopped and why |
| #event-alerts | Server events spotted on screen (turn on **Watch for server events** and pick events on the **Discord & alerts** page) |
| #catches | Every fish landed: name, weight, rarity and what it sells for |
| #rare-catches | Legendary and rarer fish, mutated fish, and catches worth more than **Rare catch value** |
| #lost-fish | Fish that got away and shakes that timed out, with the reason |
| #fish-worth | One message, kept up to date, with the total value of everything caught this run |
| #hourly-report | Each hour while fishing: catches, value earned and catch rate |
| #session-summary | A full report when a session ends |
| #goals-and-streaks | Session goals reached and new best streaks |
| #logs | The log's warnings and errors, a few at a time |
| #app-updates | New versions of Fischy Macro |

With webhooks you pick the channel for each; the bot makes these for you. Turn any of them off under
**What gets posted** under Alerts > Discord & events. Demo (test mode) sessions are left out
unless you turn on **Include demo sessions**.

## Asking the bot (bot only)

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

## Remote control (bot only, off by default)

Turn on **Let Discord control the macro** under Alerts > Discord & events to add four commands to your server:

| Command | What it does |
| --- | --- |
| `/stop` | Stops the macro. |
| `/pause` | Pauses it (lets go of the mouse). |
| `/resume` | Carries on after a pause. Roblox must still be the focused window on your PC. |
| `/screenshot` | A picture of the Roblox window, only you see it. |

How it is locked down:

- Off until you turn it on. Turning it off removes the commands from your server again.
- Only the **server owner** can use them, even if *Only the server owner can ask* is off, and Discord hides them from everyone but the server's admins.
- Only in the server the bot was set up in, and only in the Fischy Macro channels.
- At most one command every 3 seconds (one picture every 10 seconds).
- Answers and pictures are only shown to you (Discord's "only you can see this").
- `/screenshot` takes the Roblox window only, never your other windows or screens, sends it straight to Discord and keeps no copy.
- The macro can **not** be started from Discord: starting always happens on your PC.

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
- Webhooks only let the app post; they can't read anything in your server. **Remove** next to a webhook
  deletes it from your PC; delete it in Discord too if you're done with it.
- **Remove bot from this app** under Alerts > Discord & events deletes the token and setup from your PC. To shut the bot
  down for good, also delete the application in the Developer Portal, or press Reset Token there.
