# Configure

This guide covers everything the bot needs before it can run. You create the bot in Discord, invite it to your server, choose the roles whose members may use it, check its permissions in the voice channels, and fill in the `.env` file. Then follow [Install](Install.md) to run the bot on your computer, or [Deploy](Deploy.md) to run it on a server.

## 1. Create the bot in Discord

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in.
2. Click **New Application** and give it a name. Members will see this name on the bot. Click **Create**.
3. On the **General Information** page, copy the **Application ID**. You need it for the invite link in step 2.
4. On the **Bot** page, click **Reset Token** and copy the token. This is your `DISCORD_TOKEN`.
   - Discord shows the token only once. If you lose it, reset it again. The old token then stops working.
   - Anyone who has the token can control the bot, so keep it private. Never commit it to git; the project's `.gitignore` already excludes `.env`.
5. On the same page, under **Privileged Gateway Intents**, turn on **Server Members Intent** and click **Save Changes**. The bot needs it to read members' roles, and to know who is in a voice channel. Leave the other two intents off.

## 2. Invite the bot to your server

You need the **Manage Server** permission on the server.

Open this link, with your Application ID in place of `APPLICATION_ID`:

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot+applications.commands&permissions=16796672
```

Choose your server and click **Authorize**. To use the bot in several servers, open the link once for each server.

The link asks for four permissions (the number 16796672 at its end) and the `applications.commands` scope, which lets the bot add `/camera`:

- **View Channels**, to see the voice channels and who is in them.
- **Send Messages** and **Embed Links**, to post the timer cards in the voice channel's chat.
- **Move Members**, to disconnect members whose camera stays off, and members the moderator kicks or bans.

The bot needs nothing more. It never joins a call, so it doesn't need **Connect** or **Speak**, nor the **Message Content Intent**. It doesn't ban members from the server, so it doesn't need **Ban Members** or **Kick Members**. Don't give it **Administrator**.

## 3. Choose the roles that may use the bot

Only members with one of these roles can use `/camera`: start a session, moderate it (stop, kick, ban, unban, hand over moderation) and see its status. Everyone in a voice channel with a session must turn their camera on, with a role or not.

1. Create a role for this, such as **Camera moderator**, or choose roles you already have, such as your moderators' role. You may list several, also from several servers.
2. In Discord, open **User Settings > Advanced** and turn on **Developer Mode**.
3. Open **Server Settings > Roles**, right-click each role and choose **Copy Role ID**. You list them in `ALLOWED_ROLE_IDS`, in step 5.

Being the server's owner or having **Administrator** doesn't count: only the roles you list do.

## 4. Check the bot's permissions in the voice channels

A camera session runs in a voice channel. Members type `/camera start` in the voice channel's **chat**: click the speech-bubble icon next to the channel's name (or open the call and its chat panel).

In each voice channel where you want sessions, the bot needs **View Channels**, **Send Messages**, **Embed Links** and **Move Members**. The invite in step 2 gives them for the whole server, so this matters only where a channel's own permissions take them away, such as a private channel the bot's role wasn't added to. `/camera start` checks them, and names any that are missing.

Members need the **Use Application Commands** permission there to type `/camera`, which `@everyone` has by default.

**If Discord refuses to disconnect a member**, for example because someone took Move Members away from the bot in that channel after the session started, the timer card says the bot couldn't disconnect them, and names the permission. A moderator's kick or ban says so too. The member then stays. Give the bot its permission back: the member gets a new 30 seconds when they next join or turn their camera off, or when the bot restarts.

## 5. Fill in the .env file

The bot reads its settings from a file named `.env` in the bot's folder, beside `main.py`. Copy `.env.example` to `.env` and fill in the values:

| Setting | Required | What it is |
|---|---|---|
| `DISCORD_TOKEN` | Yes | The token from step 1. |
| `ALLOWED_ROLE_IDS` | Yes | The IDs of the roles from step 3, separated by commas. |
| `DATABASE_PATH` | No | Where the bot keeps its SQLite database file. The default is `bot.db` in the folder the bot is started from. The folder must exist. SQLite also keeps two files beside it while the bot runs, ending in `-wal` and `-shm`. |

For example:

```sh
DISCORD_TOKEN=your-bot-token
ALLOWED_ROLE_IDS=123456789012345678, 234567890123456789
DATABASE_PATH=/opt/camerabot/bot.db
```

- Keep `.env` private, because it holds the token. On Linux, run `chmod 600 .env`.
- If a setting is also set as an environment variable, the environment variable wins over `.env`.
- Restart the bot after you change `.env`.

## 6. Check the settings

When the bot starts, it checks the settings and stops if one is wrong:

| Message | What to do |
|---|---|
| `DISCORD_TOKEN is not set. Add the bot's token to the .env file.` | Add the token. Check that the file is named `.env` and is beside `main.py`. |
| `ALLOWED_ROLE_IDS must list the numeric IDs of the roles whose members may use the bot, ...` | Paste the role IDs only, separated by commas. Copy a role's ID, not its name. |
| `Discord refused the token in DISCORD_TOKEN. ...` | The token is wrong, or it was reset. Copy a new one from the **Bot** page. |
| `Turn on the Server Members Intent ...` | Do step 1.5, then start the bot again. |

Once the bot is connected, it logs one of these for each server it is in:

- `In '<server>', members with '<role>' can use /camera`: that server is set up.
- `In '<server>', no one can use /camera: none of ALLOWED_ROLE_IDS is one of its roles`: add one of that server's roles to `ALLOWED_ROLE_IDS`, or ignore this if you don't use the bot there.

And for each role it didn't find:

- `Role <ID> in ALLOWED_ROLE_IDS is not a role of any server the bot is in`: the ID is wrong (perhaps a user's or a channel's), the role was deleted, or the bot isn't in its server.

`/camera` can take a minute to appear in Discord the first time. If it doesn't, restart your Discord app (Ctrl+R on a computer).

## Fixed settings

These are set in code, not in `.env`: the time to turn the camera on (30 seconds, `CAMERA_GRACE_PERIOD` in `bot/core/domain/session.py`), how often the timer card is redrawn (every 5 seconds), and how long a card stays once its member turned their camera on or left (15 seconds; in `bot/adapters/driving/discord/ui/timer.py`).
