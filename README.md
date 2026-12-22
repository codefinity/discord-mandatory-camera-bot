# Mandatory camera bot for Discord

This Discord bot makes cameras mandatory in a voice channel. A member with one of the bot's roles types **`/camera start`** in the voice channel's chat, and from then on everyone in the channel must have their camera on. Anyone whose camera is off gets **30 seconds**, shown as a timer, to turn it on. Otherwise the bot disconnects them from the channel. The member who started the session moderates it: they can kick or ban members, and hand moderation to someone else in the channel.

## How it works

1. A member with one of the bot's roles opens a voice channel's chat (the speech-bubble icon next to the channel's name) and types **`/camera start`**. The bot posts a card for everyone: cameras are now mandatory here, and the card names the moderator.
2. Everyone in the channel whose camera is off gets a **timer card** in the chat. The card mentions them, so Discord notifies them. It shows a bar that empties as the 30 seconds run out, the seconds left, and a live countdown.
3. If they turn their camera on in time, their card turns green and disappears. If not, the bot disconnects them from the voice channel, and the card says so.
4. The same happens to anyone who **joins** the channel with their camera off, and to anyone who **turns their camera off** during the session: 30 seconds again, with a new timer.
5. Bots in the channel, such as a music bot, are left alone. Screen sharing doesn't count as a camera.
6. The session ends when the moderator types **`/camera stop`**, or by itself when everyone has left the channel.

## Moderating

The moderator, at first the member who started the session, can use these commands in the channel's chat:

| Command | What it does |
|---|---|
| `/camera kick member` | Disconnects the member from the voice channel. They can join again, and then have 30 seconds to turn their camera on. |
| `/camera ban member` | Disconnects the member, and disconnects them again whenever they join, until the session ends. |
| `/camera unban member` | Lets a banned member join again. |
| `/camera transfer member` | Makes another member the moderator. They must be in the voice channel and have one of the bot's roles. |
| `/camera stop` | Ends the session. |

Anyone with one of the bot's roles can type **`/camera status`** to see the moderator, who has their camera off and how long they have left, who is banned, and how many members were disconnected.

## Who can use the bot

Only members with one of the roles listed in the bot's settings (`ALLOWED_ROLE_IDS`) can use `/camera`: start sessions, moderate them and see their status. Everyone else in the channel must still turn their camera on during a session.

## Limitations

- A session is for one voice channel. Stage channels aren't supported.
- A ban lasts only for its session: it keeps a member out of that channel until the session ends. It doesn't ban them from the server.
- The moderator must turn their camera on too, if they are in the call. The rule is for everyone in the channel.
- The timer cards are posted in the voice channel's chat, where everyone in the channel can see them. Discord doesn't let a bot show a private message to someone who hasn't used one of its commands.
- If the bot restarts during a session, it carries on with the session when it is back. Members who joined or turned their camera off while it was away get their 30 seconds then. A member whose 30 seconds ran out while the bot was away is disconnected as soon as it is back, if their camera is still off.

## What the bot stores

The bot keeps a small SQLite database: each session (its channel, who started it, who moderates it, when it started and ended), each countdown (whose, when it started, its deadline and how it ended), the bans, and a log of the moderators' kicks, bans, unbans and transfers. It stores Discord user, server and channel IDs, never names, messages or tokens.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server, choose the roles that may use it, and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync                          # install Python 3.14 if needed, and the dependencies
uv run pytest                    # run the tests (they don't connect to Discord)
uv run main.py                   # run the bot (needs a .env file)
uv run main.py --profile dev     # run with .env.dev and its own database, bot-dev.db
```

[Develop](docs/Develop.md) sets up the dev profile: the bot with its own settings and its own database, so you can try changes without touching the real database.

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the choices made, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design with CQRS that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
