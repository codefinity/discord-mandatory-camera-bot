# Install

This guide installs the bot on your own computer and runs it there, to try it out or to work on it. To keep the bot running day and night on a server, follow [Deploy](Deploy.md) instead.

## What you need

- A computer running Windows, macOS or Linux, with an internet connection.
- The bot set up in Discord, as described in [Configure](Configure.md), steps 1 to 4.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the bot's libraries. You don't need to install Python yourself.

## 1. Install uv

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On macOS or Linux:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Open a new terminal, then check that uv works: `uv --version`.

## 2. Get the code

Clone the repository, or copy the project folder to your computer, and open a terminal in that folder.

## 3. Install Python and the libraries

```sh
uv sync
```

This downloads Python 3.14 if your computer doesn't have it, creates a `.venv` folder in the project, and installs discord.py, SQLAlchemy, aiosqlite, python-dotenv and the test tools into it. To install only what the bot needs to run, use `uv sync --no-dev`.

## 4. Create the .env file

```sh
cp .env.example .env               # macOS or Linux
Copy-Item .env.example .env        # Windows PowerShell
```

Then fill in the values, as described in [Configure](Configure.md#5-fill-in-the-env-file).

## 5. Run the bot

```sh
uv run main.py
```

The bot logs its progress in the terminal. When it is ready, it logs `In '<server>', members with '<role>' can use /camera` for each server.

To check that it works, you need a member with one of the allowed roles (you), and preferably a second account or a friend in the call:

1. Join a voice channel, with your camera off, and open its chat (the speech-bubble icon next to its name).
2. Type `/camera start`. The bot posts "Cameras on, please" for everyone, naming you as the moderator, and a timer card for you: "@you, turn your camera on within 30 seconds."
3. Turn your camera on. Your card turns green, says "Camera on", and disappears after 15 seconds.
4. Type `/camera status`: you see the moderator, who has their camera off and how long they have left, and the bans.
5. Turn your camera off again. A new timer card appears. Leave your camera off: after 30 seconds the bot disconnects you, and the card says "Time's up". If no one else was in the call, the session ends with that, because the channel is empty: start it again to go on.
6. With a second member in the call, try `/camera kick`, `/camera ban` (they can't join again until you `/camera unban` them) and `/camera transfer` (they need one of the allowed roles).
7. Type `/camera stop`. The bot posts "Camera session ended", and cameras are no longer mandatory.

The bot creates its database, `bot.db`, in the project folder, unless `DATABASE_PATH` says otherwise. To stop the bot, press **Ctrl+C**. A session that is running carries on when the bot starts again.

Run only one copy of the bot with the same token: two copies would both answer every command, and both show timers. To try changes without touching the real database, use the dev profile, as in [Develop](Develop.md).

### Run it from VS Code

You can run the bot in VS Code's debugger, to stop at breakpoints. The debugger always uses the dev profile: the settings in `.env.dev` and the database `bot-dev.db`, never `.env` and `bot.db`. So first create `.env.dev`, as in [Develop](Develop.md#1-create-the-envdev-file).

1. Install the **Python** extension (it adds the Python Debugger).
2. Run `uv sync` once, so that the `.venv` folder exists.
3. Open **Run and Debug** (Ctrl+Shift+D), choose **Run bot (dev)**, and press **F5**.

VS Code's Python debugger puts the variables of an env file into the program's environment, and environment variables win over the bot's settings file. By default that file is `.env`, so the project's `.vscode/launch.json` and `.vscode/settings.json` name `.env.dev` instead. Keep them that way.

## Run the tests

```sh
uv run pytest
```

The tests don't connect to Discord and don't need a `.env` file. The database tests use temporary SQLite files.

## Update the bot

```sh
git pull
uv sync
uv run main.py
```

The bot adds any new table to an existing database when it starts. It doesn't change tables that already exist.
