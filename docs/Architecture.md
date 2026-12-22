# Architecture

This bot follows the architecture of `discord-spark-conversation`: a hexagonal design, with commands and queries kept apart (CQRS). As the user asked, the write side uses SQLAlchemy and the read side plain SQL.

## Hexagonal Architecture

The core holds the business logic and defines ports (interfaces) for everything it needs from outside. Adapters connect the core to the outside world:

```
                                              ┌── Discord (voice channels, members, roles, cameras, disconnecting)
Discord ──> Driving adapter -> Core -> Driven adapters ─┤
                                              ├── Write side: SQLAlchemy ─┐
                                              └── Read side: plain SQL ───┴─ one SQLite database
```

The core never imports `discord`, `sqlalchemy`, `aiosqlite`, `sqlite3` or `asyncio`. `tests/test_architecture.py` checks this. Unlike `discord-spark-conversation`, there is no REST API: none was asked for.

## Driving Adapter: Discord (`adapters/driving/discord/`)

It calls the core only through driving ports. It never imports use case classes, driven ports or driven adapters; only `main.py` does.

- `client.py`: `CameraClient`. Its intents are `guilds`, `members` and `voice_states`. `setup_hook` syncs `/camera` with Discord; `on_ready` logs which allowed roles each server has (`check_roles`) and catches up with the sessions (`resume_sessions`); `on_voice_state_update` passes every join, leave, move and camera change to the core.
- `voice.py`: turns a voice update into a `TrackVoiceStateRequest` (`voice_request`, which ignores mutes and screen sharing), runs it, and starts the timer of a new countdown. `resume_sessions` runs `SyncSessions` at start-up and starts a timer for every running countdown.
- `ui/commands.py`: the `/camera` group (`start`, `stop`, `transfer`, `kick`, `ban`, `unban`, `status`) and its cards.
- `ui/timer.py`: `CountdownTimers`, one asyncio task per running countdown. The task posts the timer card, redraws it every 5 seconds, and at the deadline runs `ExpireCountdown`, then shows how the countdown ended.
- `ui/messages.py`: replies, and `explain()`, which turns every `DomainError` into a message.

**The timer is a driving adapter.** The core decides what a countdown is, when it is due and what happens then (`ExpireCountdown`). Something must call the core at the deadline; that is the timer, as a slash command is what calls `StartSession`. A timer that wakes too early or twice does no harm: `ExpireCountdown` does nothing to a countdown that is closed or not yet due.

**One lock for changes that race.** `client.state_lock` is held around `StartSession`, `EndSession`, `TrackVoiceState` and `SyncSessions`, so that a member who joins while `/camera start` runs is counted once, by one of them. These four only read Discord's cache and the database, so they hold the lock for milliseconds. Kicks, bans, transfers and expiries call Discord's API, which can be slow, so they don't take the lock: the database's conditional updates and unique indexes make them safe to run alongside the others.

## Core

- `domain/`: `session.py` holds the session (`NewSession`, `Session` with `require_moderator`), the countdown (`NewCountdown.starting`, `Countdown.has_run_out`, `CountdownStatus`), `ModerationAction`, the grace period (`CAMERA_GRACE_PERIOD`, 30 seconds) and `require_someone_else`. `errors.py` holds the `DomainError` types.
- `ports/`: the interfaces the core defines. Every method is async, because discord.py runs on asyncio.
  - `driving/commands/`: `session.py` (StartSession, EndSession, TransferModeration), `moderation.py` (KickMember, BanMember, UnbanMember) and `camera.py` (TrackVoiceState, ExpireCountdown, SyncSessions).
  - `driving/queries/`: `session.py` (GetSession, GetSessionStatus) and `camera.py` (GetCountdown, ListRunningCountdowns), with their read models.
  - `driven/`: write side `SessionRepository`, `CountdownRepository`, `SessionBans`, `ModerationLog`; read side `SessionReader`; and `ChatPlatform` (Discord's voice channels, who is in them with their camera on or off, what a member may do, and disconnecting a member).
- `use_cases/`: one folder per use case, split like the driving ports. `access.py` holds the checks they share: is this a voice channel, may the member see it and do they have an allowed role, does the bot have its permissions there, is there a session, is the member its moderator. `enforcement.py` holds the steps several commands take: who in a channel is a person (not a bot), starting and closing a countdown, ending a session.

## Commands and Queries (CQRS)

| | Commands | Queries |
|---|---|---|
| Driving ports | `ports/driving/commands/` | `ports/driving/queries/` |
| Driven ports | `SessionRepository`, `CountdownRepository`, `SessionBans`, `ModerationLog` (and `ChatPlatform`) | `SessionReader` (and `ChatPlatform`) |
| Adapter | `adapters/driven/sqlalchemy/`: **SQLAlchemy ORM**, async | `adapters/driven/sqlite/`: **plain SQL** with aiosqlite |
| Works with | domain entities (`Session`, `Countdown`) | read models (frozen dataclasses defined with the query ports) |

- **Commands** change the database through the write side and return at most an ID: `StartSession`, `EndSession` and `TransferModeration` return the session's ID, `TrackVoiceState` the ID of a new countdown (or None). The caller then asks a query for anything it displays: after `/camera start`, the UI runs `GetSession` for the card and `ListRunningCountdowns` for the timers; each timer runs `GetCountdown`.
- **Queries** never change anything. They read through `SessionReader` (and `GetSessionStatus` asks `ChatPlatform` who may see it), and return read models, never domain entities. The read side's connection is opened with `PRAGMA query_only`, so SQLite itself refuses a write from it.
- Commands never use `SessionReader`, and queries never use the write side's ports. The write side never imports `aiosqlite` or `sqlite3`, and the read side never imports `sqlalchemy`. `tests/test_architecture.py` checks all four.
- Both sides use **one database**. There is no separate read database and no command bus: the read side's SQL reads the tables the write side keeps, and the `DiscordUseCases` container plays the part of a bus.
- **The write side owns the schema.** The tables are the SQLAlchemy models in `adapters/driven/sqlalchemy/models.py`; `Database.open` creates any that are missing at start-up. The read side's SQL in `adapters/driven/sqlite/session_reader.py` must follow them; `tests/test_sqlite_session_reader.py` runs it against tables the write side created.

## Rules that live in the core

- A session belongs to one voice channel; a channel has at most one session at a time (`ux_sessions_active_channel`, a unique index on the channel of sessions not ended). Starting one needs a voice channel the member can see, one of the allowed roles, and the bot's permissions there (View Channels, Send Messages, Embed Links, Move Members).
- During a session, each person connected to its channel with their camera off has one running countdown (`ux_camera_countdowns_running`), with a deadline 30 seconds after it started. Bots have none. A countdown that is already running keeps its deadline, so a voice update seen twice, or a restart, can't give a member more time.
- A countdown ends as: `camera_on` (the member turned it on), `left` (they left, moved, or were kicked or banned), `disconnected` (the deadline passed and the bot disconnected them), `failed` (the bot was not allowed to), or `ended` (the session ended). `CountdownRepository.close` changes only a countdown that is still running, so of two outcomes that race, the first counts.
- At the deadline, `ExpireCountdown` asks Discord again: a member who left or turned their camera on in the last moment is not disconnected.
- Only the moderator, with an allowed role, may stop, kick, ban, unban and transfer (`access.require_moderated_session`). Moderators can't act on themselves. A transfer target must be connected to the channel, a person, and have an allowed role. `SessionRepository.transfer` changes the moderator only if the actor still is the moderator, in one `UPDATE`, so of two transfers at once the first wins.
- A ban lasts until it is lifted or its session ends. `TrackVoiceState` and `SyncSessions` disconnect a banned member who joins.
- The session ends when its moderator stops it, or when no people are left in its channel after someone leaves (`TrackVoiceState`, `SyncSessions`). Its running countdowns end with it.
- Time comes from an injected clock (`now`, defaulting to `utc_now`), and the grace period is injected too, so tests control both.

A slash command alone proves nothing: every check runs in the use case.

## Driven Adapters

- Discord (`adapters/driven/discord/`): implements `ChatPlatform` with discord.py. Only `discord.VoiceChannel` is a voice channel (stage channels are not). `voice_members` reads the channel's members from the cache, with their camera (`VoiceState.self_video`; screen sharing is `self_stream` and doesn't count). `disconnect` calls `member.move_to(None)`, with a reason for the server's audit log, only if the member is still in that channel; it reports `FORBIDDEN` when Discord refuses.
- SQLAlchemy (`adapters/driven/sqlalchemy/`): the write side. `database.py` opens the async engine (SQLite through aiosqlite, with foreign keys and write-ahead logging on) and tells a unique-index violation from other integrity errors (`is_unique_violation`); `models.py` is the schema; one module per write port.
- SQLite (`adapters/driven/sqlite/`): the read side, plain SQL with aiosqlite.

To move to Postgres: point the SQLAlchemy engine at Postgres (the models, with their partial indexes, already compile for it, and `is_unique_violation` knows Postgres's code), and add a read-side adapter for Postgres with the same SQL. The core does not change.

## Composition Root

`main.py` reads `.env` (or `.env.<profile>`), opens the database (write side first, because it creates the tables), builds the adapters, passes them to the use cases (`build_use_cases`), and runs the Discord client until it stops. It is the only file that knows which adapters are in use. The `ChatPlatform` needs the client, so `main.py` creates the client first and then sets `client.use_cases`.

## Data Ownership

Discord owns servers, channels, members, roles, permissions and who is in a call with their camera on. The bot asks Discord each time instead of keeping a copy. Which roles may use the bot is a setting (`ALLOWED_ROLE_IDS` in `.env`), not data. The database stores only what Discord doesn't know:

- `sessions`: each session, its server and voice channel, who started it, who moderates it, when it started, and when and by whom it ended;
- `camera_countdowns`: each countdown, its session and member, when it started, its deadline, how it ended (its status) and when;
- `session_bans`: each ban, its session and member, who banned them and when, and who lifted it and when;
- `moderation_actions`: each kick, ban, unban and transfer, by whom, of whom, and when.

Discord IDs are BIGINT. Times are UTC: a countdown's start and deadline come from the core's clock; the other times from the database's `CURRENT_TIMESTAMP`. Rows are never deleted.

## Folder Layout

```
bot/
  core/
    domain/            # session.py (session, countdown, grace period), errors.py
    ports/
      driving/
        commands/      # session.py, moderation.py, camera.py
        queries/       # session.py, camera.py (with the read models)
      driven/          # write side, read side, ChatPlatform
    use_cases/         # access.py and enforcement.py, shared steps
      commands/        # one folder per command
      queries/         # one folder per query
  adapters/
    driving/
      discord/         # client.py, voice.py, use_cases.py (DiscordUseCases)
        ui/            # commands.py, timer.py, messages.py
    driven/
      discord/         # ChatPlatform implementation
      sqlalchemy/      # write side: database.py, models.py (schema), repositories
      sqlite/          # read side: session_reader.py (plain SQL)
main.py                # composition root
```
