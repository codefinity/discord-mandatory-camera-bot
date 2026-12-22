# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

This is a Discord bot that makes cameras mandatory in a voice channel. In a voice channel's chat (Discord's "text in voice"), a member with an allowed role types `/camera start`; from then on every person in the channel with their camera off gets 30 seconds, shown as a timer card, before the bot disconnects them. The starter moderates the session: `/camera kick`, `ban`, `unban`, `transfer`, `stop`; anyone with an allowed role can see `/camera status`. It is written in Python, and follows the architecture of the sibling project `discord-spark-conversation`. Every feature in `docs/Features.md` is built and tested, but the bot has not yet been run against a live Discord server. The specification lives in `docs/`, and you should read it before you design anything:

- `docs/Features.md`: the request as the user wrote it, how each feature is built, the choices made without asking the user (to confirm), and the open questions.
- `docs/Architecture.md`: the hexagonal design with CQRS that you must follow.
- `docs/Technology.md`: the stack (Python, discord.py, SQLAlchemy, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/Documents.md`: the user docs. They are written: `README.md` (at the root), `docs/Configure.md` (Discord setup, permissions, roles, `.env`, start-up messages), `docs/Install.md` (run locally), `docs/Deploy.md` (systemd on Ubuntu 20.04.6) and `docs/Develop.md` (the dev profile: `.env.dev`, `bot-dev.db`, debugging, an optional test bot). Keep them in step when behaviour, settings or permissions change. The invite link in Configure.md encodes the permissions as the integer 16796672 (View Channels 1024 + Send Messages 2048 + Embed Links 16384 + Move Members 16777216) with the scopes `bot applications.commands`.

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`, and `pyproject.toml` requires `>=3.14`.

```sh
uv sync                                    # create .venv and install dependencies
uv run main.py                             # run the bot (needs a .env file; see .env.example)
uv run main.py --profile dev               # run with .env.dev and bot-dev.db (copied from .env.example; docs/Develop.md)
uv run pytest                              # run all tests
uv run pytest tests/test_camera.py         # run one test file
uv run pytest -k "deadline"                # run tests whose names match
uv add <pkg>                               # add a runtime dependency
uv add --dev <pkg>                         # add a dev-only dependency
```

If a conda or other virtualenv is active, uv warns that `VIRTUAL_ENV` doesn't match `.venv`; prefix the command with `VIRTUAL_ENV=` (bash) to silence it. No linter or formatter is configured yet. Tests call use cases with `asyncio.run`; there is no pytest-asyncio.

## Code layout

```
bot/core/domain/                  session.py (NewSession, Session.require_moderator, NewCountdown.starting, Countdown.has_run_out,
                                  CountdownStatus, ModerationAction, CAMERA_GRACE_PERIOD = 30 s, utc_now,
                                  require_someone_else), errors.py (DomainError types)
bot/core/ports/driving/commands/  session.py (StartSession, EndSession, TransferModeration), moderation.py (KickMember,
                                  BanMember, UnbanMember), camera.py (TrackVoiceState, ExpireCountdown, SyncSessions)
bot/core/ports/driving/queries/   session.py (GetSession, GetSessionStatus; SessionCard, BannedMember, SessionStatus),
                                  camera.py (GetCountdown, ListRunningCountdowns; CountdownCard)
bot/core/ports/driven/            write side: SessionRepository, CountdownRepository, SessionBans, ModerationLog;
                                  read side: SessionReader; ChatPlatform (VoiceChannelInfo with missing_permissions,
                                  MemberAccess, VoiceMember with camera_on, disconnect -> Disconnection)
bot/core/use_cases/commands/      one folder per command, implementing its port
bot/core/use_cases/queries/       one folder per query, implementing its port
bot/core/use_cases/access.py      require_voice_channel, has_allowed_role, require_allowed, require_bot_permissions,
                                  require_session, require_moderated_session
bot/core/use_cases/enforcement.py people (humans in a channel), start_countdown, close_countdown, end_session
bot/adapters/driving/discord/     client.py (CameraClient: intents, tree, timers, state_lock, on_ready -> check_roles +
                                  resume_sessions, on_voice_state_update), voice.py (voice_request, track_voice_state,
                                  resume_sessions), use_cases.py (DiscordUseCases)
bot/adapters/driving/discord/ui/  commands.py (the /camera group and its cards), timer.py (CountdownTimers, timer and
                                  outcome cards), messages.py (replies; explain() maps every DomainError to text)
bot/adapters/driven/discord/      chat_platform.py (DiscordChatPlatform; REQUIRED_PERMISSIONS, AUDIT_LOG_REASONS)
bot/adapters/driven/sqlalchemy/   WRITE side: database.py (engine, create_all, is_unique_violation, to_column/from_column),
                                  models.py (THE schema), one module per port
bot/adapters/driven/sqlite/       READ side: session_reader.py (plain SQL over aiosqlite, PRAGMA query_only)
main.py                           composition root: reads .env or .env.<profile> (read_env, load_settings, check_separate),
                                  build_use_cases() wires DiscordUseCases, runs the client
tests/                            fakes.py + conftest.py (FakeClock, FakeChatPlatform, FakeStore behind all five storage
                                  ports; IDs for channels the stranger can't see, channels lacking bot permissions, a
                                  music bot with an allowed role); discord_fakes.py (FakeClient, FakeInteraction,
                                  FakeVoiceChat, FakeTimers); use case tests; real-database tests for each side;
                                  test_round_trip.py; test_timer.py (real asyncio, 0.4 s grace); test_architecture.py
```

All ports are async ABCs. A new use case is either a command or a query, and needs a driving port in `ports/driving/commands/` or `ports/driving/queries/`, an implementation in `use_cases/commands/<name>/` or `use_cases/queries/<name>/`, a field in `DiscordUseCases`, wiring in `main.build_use_cases` (`tests/test_architecture.py` fails if a driving port isn't wired), and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain` (`tests/test_discord_ui.py` fails if one is missing). Driving adapters import only driving ports, request types, read models and domain types, never use case classes, driven ports or driven adapters; only `main.py` does.

## Architecture

`docs/Architecture.md` has the full design. These are the rules that are easiest to break; `tests/test_architecture.py` checks the first four:

- **The core stays pure.** `bot/core/` must not import `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `asyncio`. Test use cases with the fakes in `tests/fakes.py`. Time is injected: use cases take `now` (defaulting to `utc_now`) and `grace` (defaulting to `CAMERA_GRACE_PERIOD`), and tests pass a `FakeClock`.
- **CQRS, by the user's choice: SQLAlchemy for the write side, plain SQL for the read side.** Commands use only the write ports, implemented with the SQLAlchemy ORM in `adapters/driven/sqlalchemy/`. Queries use only `SessionReader`, implemented with hand-written SQL over aiosqlite in `adapters/driven/sqlite/`, and `ChatPlatform`. Don't use SQLAlchemy in the read side or raw SQL in the write side.
- **Commands return at most an ID; queries return read models.** `StartSession` returns the session's ID, and the UI then asks `GetSession` for the card and `ListRunningCountdowns` for the timers to start. `TrackVoiceState` returns a new countdown's ID or None. Queries never return domain entities and never change anything; the read connection is `PRAGMA query_only`.
- **Driving adapters call the core only through driving ports.** There is one: Discord. There is no REST API (none was asked for).
- **The write side owns the schema.** The tables are the models in `adapters/driven/sqlalchemy/models.py`; `Database.open` runs `create_all`, which adds missing tables but never alters existing ones. When you change a table, change the read side's SQL too (`tests/test_sqlite_session_reader.py` runs it against the models' tables), and remember that existing databases are not migrated: there is no Alembic yet.
- **One database, two connections.** The SQLAlchemy engine and the reader's aiosqlite connection open the same SQLite file. `database.py` turns on `foreign_keys` and WAL for every write connection. `main.run` opens the write side first, because it creates the tables.
- **Races are settled by the database, not by locks.** Inserts that must be unique (one active session per channel, one running countdown per member and session, one ban in force) rely on partial unique indexes; the repository catches the `IntegrityError` and returns None/False only if `is_unique_violation` says so, else re-raises. Updates are conditional (`WHERE status = 'running'`, `ended_at IS NULL`, `moderator_id = :actor`, `lifted_at IS NULL`) and check `rowcount == 1`: the first of two racing changes wins.
- **`client.state_lock` is only for StartSession, EndSession, TrackVoiceState and SyncSessions**, which read Discord's cache and the database, so that a voice update during `/camera start` isn't counted twice or missed. Never hold it around a Discord REST call (disconnecting, posting a card): kicks, bans, transfers and expiry run without it, and a slow REST call under the lock could make `/camera start` miss Discord's 3-second reply limit.
- **Discord owns servers, channels, members, roles, permissions and cameras.** Ask `ChatPlatform` each time; don't copy them into the database. Which roles may use the bot is configuration (`ALLOWED_ROLE_IDS`), passed to the use cases by `main.build_use_cases`, not data.
- **`main.py` is the composition root.** It is the only place that reads `.env` and chooses the adapters. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`.

## Domain rules (from `docs/Features.md`)

- **Sessions:** one per voice channel at a time (`ux_sessions_active_channel`). `/camera start` needs a `discord.VoiceChannel` (not stage, not text) the member can see, an allowed role, and the bot's View Channels, Send Messages, Embed Links and Move Members there (`BotLacksPermissions` names the missing ones). `interaction.channel_id` in a voice channel's chat is the voice channel's ID. The starter is the moderator; the moderator need not be in the call.
- **Countdowns:** each human (`VoiceMember.is_bot` false) connected with `camera_on` false has one running countdown (`ux_camera_countdowns_running`), `deadline = started_at + grace`. Started by StartSession (everyone present), TrackVoiceState (join or camera off) and SyncSessions (after a restart). An already-running countdown keeps its deadline. `voice_request` ignores updates that change neither the channel nor `self_video`, so mutes and screen sharing (`self_stream`) do nothing.
- **Outcomes** (`CountdownStatus`): `camera_on`, `left` (left, moved, kicked, banned), `disconnected` (deadline passed, bot disconnected them), `failed` (Discord refused: Forbidden), `ended` (session ended). `ExpireCountdown` does nothing to a closed or not-yet-due countdown, closes it as `ended` if the session is gone, and asks `voice_members` again before disconnecting, so a last-moment camera or leave wins. A `failed` member is not retried until their next voice update or a restart.
- **Moderation:** only the current moderator, still holding an allowed role (`require_moderated_session`), may stop, kick, ban, unban and transfer; never on themselves (`require_someone_else`). Kick = `disconnect` (they may rejoin). Ban = a `session_bans` row, then disconnect; a banned member is disconnected on every join until `/camera unban` or the session ends; a ban stands even if Discord refuses the disconnect. Transfer: target in `voice_members`, not a bot, with an allowed role; `SessionRepository.transfer(from_id=actor)` so the first of two wins. Every kick, ban, unban and transfer goes in `moderation_actions`.
- **Auto-end:** after a leave or move (TrackVoiceState) or at start-up (SyncSessions), a session whose channel has no humans, or is gone, ends (`ended_by` NULL). `end_session` always closes the running countdowns as `ended`.
- **Access:** only `ALLOWED_ROLE_IDS` count (no Administrator or owner bypass), for every subcommand including `status`. `require_allowed` checks visibility first (`CannotViewChannel`), then the role (`MissingRole`).

## discord.py details that matter here

- Intents: `guilds`, `voice_states` and `members`. **Members is privileged** and must be turned on in the Developer Portal; without it discord.py raises `PrivilegedIntentsRequired`, which `main.main` turns into a message. `DiscordChatPlatform.member_access` uses the member cache and falls back to `fetch_member`; `voice_members` reads `channel.members` (the voice cache). The bot never joins a call, so `CameraClient.__init__` turns off the PyNaCl and davey warnings.
- Disconnecting is `member.move_to(None, reason=...)` (Move Members; role hierarchy doesn't apply), only if `member.voice.channel.id` is still the session's channel. `discord.Forbidden` -> `Disconnection.FORBIDDEN`, `NotFound` or not connected -> `NOT_CONNECTED`.
- **Timers** (`ui/timer.py`, `CountdownTimers`): one asyncio task per running countdown, started with `track(id)` (idempotent) and forgotten by a done-callback (a task cancelled before it starts never runs a `finally`). `refresh()` wakes every task to re-read its countdown after something may have closed it. The card is posted with `AllowedMentions(users=[member])` so only that member is pinged; the bar is redrawn every `TICK` (5 s) in a background task so a slow edit never delays the deadline, and Discord's relative timestamp `<t:…:R>` counts down live between redraws. At the deadline it runs `ExpireCountdown`, retrying up to `EXPIRY_ATTEMPTS` times `RETRY` seconds apart. The outcome card replaces it; `disconnected` and `failed` cards stay, others are deleted after `OUTCOME_SECONDS` (15 s). A failure to post is logged, and enforcement goes on without a card. `client.close()` stops the timers; countdowns stay stored and resume at the next start.
- `tree.sync()` runs in `setup_hook` on every start; it replaces the bot's global commands, so it is idempotent. The `/camera` group is `guild_only`.
- Replies: start, stop and transfer are public (transfer pings only the new moderator, the others ping no one: `AllowedMentions.none()`); kick and ban defer ephemerally with `thinking=True` (they call Discord's API) and answer with a followup; unban, status and every refusal are ephemeral. Slash command errors go through `tree.error` -> `report_failure`.
- Permissions: replies to interactions need no channel permissions, but the timer cards are ordinary messages posted with `channel.send`, so the bot needs View Channels, Send Messages and Embed Links in the voice channel, and Move Members to disconnect.

## Database schema

Defined in `bot/adapters/driven/sqlalchemy/models.py`, created by `Database.open`:

- `sessions`: `id` INTEGER PK, `guild_id`, `channel_id`, `moderator_id`, `started_by`, `started_at`, `ended_at`, `ended_by`. CHECK that `ended_by` is set only when `ended_at` is. Partial unique index `ux_sessions_active_channel` on `channel_id` WHERE `ended_at IS NULL`.
- `camera_countdowns`: `id` INTEGER PK, `session_id` FK, `user_id`, `started_at`, `deadline`, `status` ('running'/'camera_on'/'left'/'disconnected'/'failed'/'ended'), `closed_at`. CHECKs on status, `deadline > started_at`, and running exactly when `closed_at IS NULL`. Partial unique index `ux_camera_countdowns_running` on (`session_id`, `user_id`) WHERE `status = 'running'`; indexes on (`session_id`, `status`) and `status`.
- `session_bans`: `id` INTEGER PK, `session_id` FK, `user_id`, `banned_by`, `banned_at`, `lifted_by`, `lifted_at`. CHECK that `lifted_by` and `lifted_at` are both set or both NULL. Partial unique index `ux_session_bans_in_force` on (`session_id`, `user_id`) WHERE `lifted_at IS NULL`.
- `moderation_actions`: `id` INTEGER PK, `session_id` FK, `action` ('kick'/'ban'/'unban'/'transfer'), `actor_id`, `target_id`, `acted_at`. Index on (`session_id`, `action`).

Discord IDs are BIGINT. Times are UTC, stored naive: a countdown's `started_at` and `deadline` come from the core's clock (`database.to_column` drops the zone after converting to UTC); every other time is the database's `CURRENT_TIMESTAMP`, stored by SQLite as text like `2026-12-22 09:30:00`. The read side parses with `datetime.fromisoformat` and attaches UTC; the write side's `from_column` does the same. Rows are never deleted.

## Configuration and deployment

- Settings come from `.env` (ignored by git): `DISCORD_TOKEN`, `ALLOWED_ROLE_IDS` (`main.parse_ids`, commas, at least one) and optionally `DATABASE_PATH` (default `bot.db`). `.env.example` documents them. Environment variables win over the file. `.env` is read from the project folder (beside `main.py`); `DATABASE_PATH` is relative to the working directory. The grace period (30 s) is a constant, not a setting.
- **Profiles** (the dev environment): `--profile NAME` reads only `.env.NAME`, never `.env`, and defaults the database to `bot-NAME.db`. There is no separate template: `.env.dev` is copied from `.env.example`. A profile may use the same `DISCORD_TOKEN` and roles as `.env`; `check_separate` refuses only a profile whose resolved database path equals `.env`'s. With a shared token, only one copy may be online at a time (both would answer every command and disconnect members); Develop.md says so and offers an optional test bot. `load_settings` takes `environ` and `directory` so tests don't touch `os.environ`; nothing calls `load_dotenv`.
- **Debugging uses `.env.dev`.** VS Code's Python debugger injects an env file into the process (`${workspaceFolder}/.env` by default), and environment variables win over the settings file, so every configuration in `.vscode/launch.json` sets `"envFile": "${workspaceFolder}/.env.dev"` (the bot also gets `--profile dev`), and `.vscode/settings.json` sets `python.envFile` to `.env.dev` and `python.terminal.useEnvFile` to false. There is no launch configuration for the real `.env`; run it with `uv run main.py`. `tests/test_dev_environment.py` checks this.
- The deployment target is **Ubuntu 20.04.6 LTS**. Its system Python is 3.8, so Deploy.md provisions Python 3.14 through uv (`uv python install`), not apt. The bot needs no inbound port, so there is no nginx.
