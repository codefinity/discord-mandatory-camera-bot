"""Starts the bot.

This is the composition root: the only place that reads the configuration and
decides which adapters the core uses.
"""

import argparse
import asyncio
import logging
import os
import re
from collections import ChainMap
from collections.abc import Callable, Mapping
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import discord
from dotenv import dotenv_values

from bot.adapters.driven.discord.chat_platform import DiscordChatPlatform
from bot.adapters.driven.sqlalchemy.countdown_repository import SqlAlchemyCountdownRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.moderation_log import SqlAlchemyModerationLog
from bot.adapters.driven.sqlalchemy.session_bans import SqlAlchemySessionBans
from bot.adapters.driven.sqlalchemy.session_repository import SqlAlchemySessionRepository
from bot.adapters.driven.sqlite.session_reader import SqliteSessionReader
from bot.adapters.driving.discord.client import CameraClient
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.domain.session import CAMERA_GRACE_PERIOD, utc_now
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.use_cases.commands.ban_member import BanMember
from bot.core.use_cases.commands.end_session import EndSession
from bot.core.use_cases.commands.expire_countdown import ExpireCountdown
from bot.core.use_cases.commands.kick_member import KickMember
from bot.core.use_cases.commands.start_session import StartSession
from bot.core.use_cases.commands.sync_sessions import SyncSessions
from bot.core.use_cases.commands.track_voice_state import TrackVoiceState
from bot.core.use_cases.commands.transfer_moderation import TransferModeration
from bot.core.use_cases.commands.unban_member import UnbanMember
from bot.core.use_cases.queries.get_countdown import GetCountdown
from bot.core.use_cases.queries.get_session import GetSession
from bot.core.use_cases.queries.get_session_status import GetSessionStatus
from bot.core.use_cases.queries.list_running_countdowns import ListRunningCountdowns

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent
PROFILE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
ROLES_EXAMPLE = "ALLOWED_ROLE_IDS=123456789012345678, 234567890123456789"


@dataclass(frozen=True)
class Settings:
    token: str
    allowed_role_ids: frozenset[int]
    database_path: Path


def parse_ids(raw: str) -> frozenset[int]:
    """Parse Discord IDs separated by commas, or raise ValueError.

    Spaces and empty entries (such as a trailing comma) are ignored.
    """
    entries = [entry.strip() for entry in raw.split(",") if entry.strip()]
    if not entries or not all(entry.isdecimal() for entry in entries):
        raise ValueError(f"not a list of IDs: {raw!r}")
    return frozenset(int(entry) for entry in entries)


def env_file(profile: str | None, directory: Path = PROJECT_DIR) -> Path:
    """The file a profile's settings are in: .env, or .env.<profile> for a named profile such as dev."""
    return directory / (".env" if profile is None else f".env.{profile}")


def default_database_path(profile: str | None) -> Path:
    """bot.db, or bot-<profile>.db for a named profile, so that each profile has its own database."""
    return Path("bot.db" if profile is None else f"bot-{profile}.db")


def read_env(
    profile: str | None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Mapping[str, str]:
    """A profile's settings: the values in its file, where environment variables win.

    A named profile reads only its own file, never .env, so it can't pick up the
    real bot's settings. Its file must exist; .env may be missing, because the
    settings can all come from environment variables.
    """
    path = env_file(profile, directory)
    if profile is not None:
        if not PROFILE_NAME.fullmatch(profile):
            raise SystemExit(f"{profile!r} is not a profile name. Use lowercase letters, digits, - and _, such as dev.")
        if not path.is_file():
            raise SystemExit(
                f"There is no {path.name} file for the {profile} profile. Copy .env.example to "
                f"{path.name} and fill it in (see docs/Develop.md)."
            )
    values = dotenv_values(path) if path.is_file() else {}
    return ChainMap(dict(environ), {key: value for key, value in values.items() if value is not None})


def check_separate(profile: str, *, database_path: Path, directory: Path = PROJECT_DIR) -> None:
    """Refuse a named profile that uses the database that .env uses.

    A profile may use the same bot (token) and roles as .env, but a shared
    database would mix test sessions with the real ones.
    """
    default_file = env_file(None, directory)
    if not default_file.is_file():
        return
    defaults = dotenv_values(default_file)
    name = env_file(profile, directory).name
    default_database = Path((defaults.get("DATABASE_PATH") or "").strip() or default_database_path(None))
    if database_path.resolve() == default_database.resolve():
        raise SystemExit(
            f"{name} uses the same database as .env ({default_database}). Remove DATABASE_PATH "
            f"from {name}, so that the {profile} profile uses {default_database_path(profile)}."
        )


def load_settings(
    profile: str | None = None, *, environ: Mapping[str, str] = os.environ, directory: Path = PROJECT_DIR
) -> Settings:
    """Read the settings of a profile: .env by default, or .env.<profile>, such as .env.dev."""
    values = read_env(profile, environ=environ, directory=directory)
    name = env_file(profile, directory).name

    token = values.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit(f"DISCORD_TOKEN is not set. Add the bot's token to the {name} file.")

    try:
        allowed_role_ids = parse_ids(values.get("ALLOWED_ROLE_IDS", ""))
    except ValueError:
        raise SystemExit(
            f"ALLOWED_ROLE_IDS must list the numeric IDs of the roles whose members may use the bot, "
            f"separated by commas, in {name}, such as: {ROLES_EXAMPLE}"
        ) from None

    database_path = Path(values.get("DATABASE_PATH", "").strip() or default_database_path(profile))
    if profile is not None:
        check_separate(profile, database_path=database_path, directory=directory)

    return Settings(token=token, allowed_role_ids=allowed_role_ids, database_path=database_path)


def build_use_cases(
    *,
    platform: ChatPlatform,
    sessions: SessionRepository,
    countdowns: CountdownRepository,
    bans: SessionBans,
    moderation_log: ModerationLog,
    reader: SessionReader,
    allowed_role_ids: frozenset[int],
    now: Callable[[], datetime] = utc_now,
    grace: timedelta = CAMERA_GRACE_PERIOD,
) -> DiscordUseCases:
    """Wire the use cases to the driven adapters: commands to the write side, queries to the read side.

    Tests pass a clock they control, and a shorter grace period.
    """
    roles = allowed_role_ids
    return DiscordUseCases(
        start_session=StartSession(
            platform=platform, sessions=sessions, countdowns=countdowns, allowed_role_ids=roles, now=now, grace=grace
        ),
        end_session=EndSession(platform=platform, sessions=sessions, countdowns=countdowns, allowed_role_ids=roles),
        transfer_moderation=TransferModeration(
            platform=platform, sessions=sessions, moderation_log=moderation_log, allowed_role_ids=roles
        ),
        kick_member=KickMember(
            platform=platform,
            sessions=sessions,
            countdowns=countdowns,
            moderation_log=moderation_log,
            allowed_role_ids=roles,
        ),
        ban_member=BanMember(
            platform=platform,
            sessions=sessions,
            countdowns=countdowns,
            bans=bans,
            moderation_log=moderation_log,
            allowed_role_ids=roles,
        ),
        unban_member=UnbanMember(
            platform=platform, sessions=sessions, bans=bans, moderation_log=moderation_log, allowed_role_ids=roles
        ),
        track_voice_state=TrackVoiceState(
            platform=platform, sessions=sessions, countdowns=countdowns, bans=bans, now=now, grace=grace
        ),
        expire_countdown=ExpireCountdown(platform=platform, sessions=sessions, countdowns=countdowns, now=now),
        sync_sessions=SyncSessions(
            platform=platform, sessions=sessions, countdowns=countdowns, bans=bans, now=now, grace=grace
        ),
        get_session=GetSession(reader=reader),
        get_session_status=GetSessionStatus(platform=platform, reader=reader, allowed_role_ids=roles),
        get_countdown=GetCountdown(reader=reader),
        list_running_countdowns=ListRunningCountdowns(reader=reader),
    )


async def run(settings: Settings) -> None:
    async with AsyncExitStack() as cleanup:
        # The write side creates the tables, so it opens first.
        database = await Database.open(settings.database_path)
        cleanup.push_async_callback(database.close)
        reader = await SqliteSessionReader.open(settings.database_path)
        cleanup.push_async_callback(reader.close)

        client = CameraClient(allowed_role_ids=settings.allowed_role_ids)
        client.use_cases = build_use_cases(
            platform=DiscordChatPlatform(client),
            sessions=SqlAlchemySessionRepository(database.sessions),
            countdowns=SqlAlchemyCountdownRepository(database.sessions),
            bans=SqlAlchemySessionBans(database.sessions),
            moderation_log=SqlAlchemyModerationLog(database.sessions),
            reader=reader,
            allowed_role_ids=settings.allowed_role_ids,
        )
        # Closing the client (also on Ctrl+C) stops the timers before the database closes.
        await cleanup.enter_async_context(client)
        await client.start(settings.token)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="main.py", description="Run the mandatory camera bot.")
    parser.add_argument(
        "--profile",
        help="read the settings in .env.PROFILE instead of .env, such as dev (see docs/Develop.md)",
    )
    args = parser.parse_args(argv)

    settings = load_settings(args.profile)
    discord.utils.setup_logging()
    log.info("Settings from %s; database %s", env_file(args.profile).name, settings.database_path.resolve())
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        pass
    except discord.LoginFailure:
        raise SystemExit(
            "Discord refused the token in DISCORD_TOKEN. Copy a new one from the Bot page of the Discord Developer Portal."
        ) from None
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "Turn on the Server Members Intent on the Bot page of the Discord Developer Portal, "
            "then start the bot again."
        ) from None


if __name__ == "__main__":
    main()
