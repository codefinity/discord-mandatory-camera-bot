# Technologies

## Language
Python 3.14 (pinned in .python-version)

## Package and environment manager
uv

## Libraries
- discord.py: receives the `/camera` commands and the members' voice updates (joins, leaves, cameras) from Discord, posts and edits the timer cards, and disconnects members
- SQLAlchemy (async ORM): the write side of the database
- aiosqlite: async access to SQLite, for SQLAlchemy and for the read side's plain SQL
- python-dotenv: loads the settings from the .env file

## Testing
pytest. The use cases are tested with fakes of every driven port; the database sides with temporary SQLite files; the Discord UI with fakes of discord.py's interactions and channels. Nothing connects to Discord.

## UI
A Discord slash command group (`/camera start`, `stop`, `status`, `kick`, `ban`, `unban`, `transfer`) used in the chat of voice channels, with embeds: a public timer card per member whose camera is off (a bar of squares redrawn every 5 seconds, and Discord's own relative timestamp, which counts down live), public cards for the session's start, end and new moderator, and ephemeral (private) replies

## Database
SQLite, in write-ahead-logging mode. The write side (SQLAlchemy) owns the schema; the read side reads it with plain SQL. It can be replaced with Postgres later without changing the core (see Architecture.md).

## Configuration
A .env file holding the bot token, the IDs of the roles whose members may use the bot, and optionally the database path. `.env.example` lists the settings. The dev profile reads `.env.dev` instead (see Develop.md).

## Deployment
Ubuntu 20.04.6 LTS server, as a systemd service. Its system Python is 3.8, so Python 3.14 is installed through uv (`uv python install`), not apt. The bot only connects out to Discord, so it needs no web server or open port.
