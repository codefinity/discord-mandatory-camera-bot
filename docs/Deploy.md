# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token and the IDs of the roles that may use it. See [Configure](Configure.md), steps 1 to 4.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.

The bot only connects out to Discord: it needs no domain, no web server and no open port.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

```sh
sudo apt update
sudo apt install -y curl git
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/camerabot camerabot
```

The bot runs as the `camerabot` user, which can't log in. Its home folder, `/opt/camerabot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user, and run steps 3 to 6 in it:

```sh
sudo -u camerabot -H bash
cd ~
git clone <repository-url> app
```

Or, without git, pack the code on your computer (leaving out `.venv`, your `.env` files and databases) and unpack it on the server:

```sh
# On your computer, in the project folder:
tar --exclude=.git --exclude=.venv --exclude=.env --exclude=.env.dev --exclude="*.db*" --exclude=__pycache__ --exclude=.pytest_cache -czf ../camerabot.tar.gz .
scp ../camerabot.tar.gz <you>@<server>:/tmp/

# On the server, in the bot user's shell:
mkdir app && tar -xzf /tmp/camerabot.tar.gz -C app
```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

`uv python install` reads `.python-version` and installs Python 3.14 under `/opt/camerabot`; you can ignore its warning about PATH. `uv sync` installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN` and `ALLOWED_ROLE_IDS`, as described in [Configure](Configure.md#5-fill-in-the-env-file). Also set `DATABASE_PATH=/opt/camerabot/bot.db`, which keeps the database safe when you replace the code.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `In '<server>', members with '<role>' can use /camera` for your server, join a voice channel, open its chat and type `/camera start`, then `/camera stop`.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this as your own user (`whoami` should not print `camerabot`):

```sh
sudo tee /etc/systemd/system/camerabot.service > /dev/null <<'EOF'
[Unit]
Description=Mandatory camera Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=camerabot
Group=camerabot
WorkingDirectory=/opt/camerabot/app
ExecStart=/opt/camerabot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now camerabot
systemctl status camerabot
```

The status should say `active (running)`.

## Everyday tasks

- **Logs**: `journalctl -u camerabot -f` (follow), `journalctl -u camerabot -b` (since boot).
- **Restart** after changing `.env`: `sudo systemctl restart camerabot`. While the bot is stopped, `/camera` doesn't answer and no one is disconnected. When it starts again, it carries on with the sessions: members whose camera is off get their 30 seconds, and a member whose time ran out while the bot was away is disconnected at once if their camera is still off.
- **Update**: as the bot's user, `cd ~/app && git pull && uv sync --frozen --no-dev`, then `exit` and `sudo systemctl restart camerabot`.
- **Back up the database** while the bot runs: `sudo apt install -y sqlite3`, then `sudo -u camerabot sqlite3 /opt/camerabot/bot.db ".backup '/opt/camerabot/bot-backup.db'"`. Don't copy `bot.db` by itself while the bot runs: recent changes may still be in `bot.db-wal`.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| The service restarts again and again | A setting is wrong. Find the reason with `journalctl -u camerabot -n 50`, then see [Check the settings](Configure.md#6-check-the-settings). |
| `status=200/CHDIR` | The code must be in `/opt/camerabot/app`: the service's `ProtectHome=yes` hides `/home`. |
| `status=203/EXEC` | `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| `/camera` doesn't appear | The bot was invited without the `applications.commands` scope. Open the invite link from Configure, step 2, again, then restart your Discord app. |
| `/camera` says only members with one of the bot's roles can use it | The member has none of the roles in `ALLOWED_ROLE_IDS`. Give them one, or add their role's ID and restart the bot. The log at start-up names the roles found in each server. |
| `/camera start` says it needs some permissions in this voice channel | The voice channel's own permissions take them away from the bot. See [Configure](Configure.md#4-check-the-bots-permissions-in-the-voice-channels). |
| The timer card says the bot couldn't disconnect a member | The bot lost **Move Members** in that channel. See [Configure](Configure.md#4-check-the-bots-permissions-in-the-voice-channels). |
| A member is disconnected the moment they join | They are banned from the session. The moderator can `/camera unban` them, or `/camera stop` the session. |
