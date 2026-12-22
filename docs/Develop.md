# Develop

The dev profile runs the bot with its own settings, in `.env.dev`, and its own database, `bot-dev.db`. It can use the same bot and the same roles as `.env`. You can try changes, debug, and start and stop test sessions without touching the real database, `bot.db`. The dev profile never reads `.env`, and never opens the database that `.env` uses.

**Run one copy at a time.** With the token in `.env`, the dev profile goes online as the real bot, with another database. Two copies online with the same token would both answer every command, and both disconnect members. So stop the real bot, on your computer or on the server, before you start the dev profile, and start the real bot again when you're done. Sessions the real bot was running are in `bot.db`, so the dev profile doesn't enforce them, and the real bot carries on with them when it starts again. To run both at once, give the dev profile a bot of its own, as in [Use a test bot](#use-a-test-bot).

First follow [Install](Install.md) steps 1 to 3, so that uv, the code and the libraries are in place.

## 1. Create the .env.dev file

Copy `.env.example` to `.env.dev`:

```sh
cp .env.example .env.dev               # macOS or Linux
Copy-Item .env.example .env.dev        # Windows PowerShell
```

Then fill in:

| Setting | What to put |
|---|---|
| `DISCORD_TOKEN` | The bot's token: the same as in `.env`, or a test bot's. |
| `ALLOWED_ROLE_IDS` | The roles that may use the bot, as in [Configure](Configure.md#3-choose-the-roles-that-may-use-the-bot): the same as in `.env`, or a role of your own, or a test server's. |
| `DATABASE_PATH` | Leave it commented out. The dev profile then uses `bot-dev.db`. Any file will do except the database that `.env` uses. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
ALLOWED_ROLE_IDS=123456789012345678
```

Git ignores `.env.dev`, as it does `.env`, so the token stays on your computer.

The bot refuses to use the dev profile if `.env.dev` names the same database as `.env`.

## 2. Run the bot with the dev profile

Stop the real bot first, if it uses the same token. Then:

```sh
uv run main.py --profile dev
```

Its first log line shows which settings and database it uses:

```
[2026-12-22 09:30:00] [INFO    ] __main__: Settings from .env.dev; database C:\...\discord-mandatory-camera-bot\bot-dev.db
```

When it is ready, it logs `In '<server>', members with '<role>' can use /camera` for each server.

In VS Code, open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)** and press **F5**. You can set breakpoints in the code. Debugging always uses `.env.dev`: the project's VS Code settings load it in place of `.env`, which VS Code would otherwise load. [Install](Install.md#run-it-from-vs-code) explains the setup.

To stop it, press **Ctrl+C** in the terminal, or **Shift+F5** in VS Code. Restart it after you change the code or `.env.dev`. A breakpoint pauses the timers too: a member whose deadline passed while the bot was paused is disconnected when you go on, if their camera is still off.

## 3. Try it in Discord

You need a second Discord account, or a friend, to try everything: some steps end the session when the channel empties.

- Join a voice channel with your camera off, open its chat (the speech-bubble icon next to its name), and type `/camera start`. The bot posts "Cameras on, please" for everyone, and a timer card that mentions you. Watch the squares go out every 5 seconds while Discord's own countdown ticks each second. Turn your camera on in time: the card turns green and goes after 15 seconds.
- Have the second account join with its camera off: it gets a card. Let it run out: the bot disconnects it, and the card says "Time's up" and stays.
- Have it join again and turn its camera on, then off: a new 30 seconds. Muting, deafening or sharing the screen changes nothing.
- `/camera kick` it, `/camera ban` it (it is disconnected again each time it joins), then `/camera unban` it. `/camera status` shows the bans, and how many members were disconnected and kicked so far.
- Give the second account an allowed role, have it join, and `/camera transfer` to it: it is the moderator now, and your `/camera stop` is refused. A transfer to a member without an allowed role, or not in the channel, is refused.
- Stop the bot during a session, change cameras, and start it again: it carries on, giving members whose camera is off their 30 seconds.
- Leave the channel with everyone: the session ends by itself.
- Without an allowed role, `/camera` answers only you that you can't use it. In a text channel, it says to use it in a voice channel's chat.

The sessions are in `bot-dev.db` only; the real bot never enforces them.

## Start afresh

To empty the dev database, stop the bot and delete `bot-dev.db` and the files beside it:

```sh
rm -f bot-dev.db bot-dev.db-wal bot-dev.db-shm                # macOS or Linux
Remove-Item bot-dev.db* -ErrorAction SilentlyContinue         # Windows PowerShell
```

This forgets every session, countdown, ban and moderation action in the dev database. The real `bot.db` is not touched. The bot creates a new, empty database when it starts.

## Use a test bot

To run the dev profile while the real bot runs, for example once it is deployed, give the dev profile a bot of its own in a test server:

1. **Create a test server.** In Discord, click **+** (**Add a Server**) at the bottom of the server list, then **Create My Own**, and give it a name. Create a voice channel, and a role for the bot's users, and give yourself that role.
2. **Create the test bot.** In the [Discord Developer Portal](https://discord.com/developers/applications), create a second application, as in [Configure](Configure.md#1-create-the-bot-in-discord) step 1: copy its Application ID, reset and copy its token, and turn on **Server Members Intent**. Invite it to the test server with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server) step 2, using the test application's ID.
3. **Change `.env.dev`.** Put in the test bot's token and the test server's role ID.

A test server also lets you try things you wouldn't do to real members, such as taking **Move Members** away from the bot in the voice channel, to see the "couldn't disconnect" card, or making a channel private to the bot, to see `/camera start` name the missing permissions.

## Run the tests

```sh
uv run pytest
```

The tests need neither `.env` nor `.env.dev`. They connect to nothing, and use temporary databases. The timer tests run real timers, shortened to a fraction of a second. In VS Code, the **Run tests** launch configuration runs them in the debugger.

## Other profiles

`--profile NAME` reads `.env.NAME`, and uses the database `bot-NAME.db` unless `DATABASE_PATH` says otherwise. So you can have more than one, such as `--profile staging`. Profile names use lowercase letters, digits, `-` and `_`. Every profile must have a database of its own, different from the one `.env` uses.

Without `--profile`, the bot reads `.env`, as on the server.

## Messages

| Message | What to do |
|---|---|
| `There is no .env.dev file for the dev profile. ...` | Do step 1. The file must be in the project folder, beside `main.py`. |
| `.env.dev uses the same database as .env ...` | Remove `DATABASE_PATH` from `.env.dev`. |
| `In '<server>', no one can use /camera: ...` or `Role <ID> in ALLOWED_ROLE_IDS is not a role of any server the bot is in` | See the start-up messages in [Configure](Configure.md#6-check-the-settings). |
| A command answers twice, a member gets two timer cards, or a copy of the bot logs that an interaction was already acknowledged | Two copies of the bot run with the same token. Stop one. |
