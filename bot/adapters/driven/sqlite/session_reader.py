"""Reads sessions and countdowns with plain SQL (read side; driven adapter for the SessionReader port).

The queries read the tables the write side defines in
adapters/driven/sqlalchemy/models.py, and build read models straight from the
rows. The connection is opened with PRAGMA query_only, so SQLite itself refuses
any write that slips in here.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Self

import aiosqlite

from bot.core.domain.session import CountdownStatus
from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driving.queries.camera import CountdownCard
from bot.core.ports.driving.queries.session import BannedMember, SessionCard, SessionStatus

# Column order matches SessionCard's fields; _to_session relies on it.
_SESSION_SQL = """
SELECT id, guild_id, channel_id, moderator_id, started_by, started_at, ended_at, ended_by
FROM sessions
"""
_ONE_SESSION_SQL = _SESSION_SQL + "WHERE id = :session_id"
_ACTIVE_SESSION_SQL = _SESSION_SQL + "WHERE channel_id = :channel_id AND ended_at IS NULL"

# Column order matches CountdownCard's fields; _to_countdown relies on it.
_COUNTDOWN_SQL = """
SELECT c.id, c.session_id, s.guild_id, s.channel_id, c.user_id, c.started_at, c.deadline, c.status
FROM camera_countdowns AS c
JOIN sessions AS s ON s.id = c.session_id
"""
_ONE_COUNTDOWN_SQL = _COUNTDOWN_SQL + "WHERE c.id = :countdown_id"
_RUNNING_SQL = (
    _COUNTDOWN_SQL
    + "WHERE c.status = 'running' AND (:session_id IS NULL OR c.session_id = :session_id)\n"
    + "ORDER BY c.deadline, c.id"
)

_BANNED_SQL = """
SELECT user_id, banned_by, banned_at
FROM session_bans
WHERE session_id = :session_id AND lifted_at IS NULL
ORDER BY id
"""

_TALLIES_SQL = """
SELECT
    (SELECT COUNT(*) FROM moderation_actions WHERE session_id = :session_id AND action = 'kick') AS kicks,
    (SELECT COUNT(*) FROM camera_countdowns WHERE session_id = :session_id AND status = 'disconnected') AS disconnects
"""


class SqliteSessionReader(SessionReader):
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        """Open the database file for reading. The write side must have created its tables first."""
        connection = await aiosqlite.connect(path)
        try:
            await connection.execute("PRAGMA query_only = ON")
        except BaseException:
            await connection.close()
            raise
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_session(self, session_id: int) -> SessionCard | None:
        row = await self._one(_ONE_SESSION_SQL, {"session_id": session_id})
        return _to_session(row) if row is not None else None

    async def status_in(self, channel_id: int) -> SessionStatus | None:
        row = await self._one(_ACTIVE_SESSION_SQL, {"channel_id": channel_id})
        if row is None:
            return None
        session = _to_session(row)
        parameters = {"session_id": session.session_id}
        countdowns = await self._all(_RUNNING_SQL, parameters)
        banned = await self._all(_BANNED_SQL, parameters)
        kicks, disconnects = await self._one(_TALLIES_SQL, parameters)
        return SessionStatus(
            session=session,
            countdowns=tuple(_to_countdown(countdown) for countdown in countdowns),
            banned=tuple(
                BannedMember(user_id=user_id, banned_by=banned_by, banned_at=_utc(banned_at))
                for user_id, banned_by, banned_at in banned
            ),
            kicks=kicks,
            disconnects=disconnects,
        )

    async def get_countdown(self, countdown_id: int) -> CountdownCard | None:
        row = await self._one(_ONE_COUNTDOWN_SQL, {"countdown_id": countdown_id})
        return _to_countdown(row) if row is not None else None

    async def running_countdowns(self, session_id: int | None = None) -> list[CountdownCard]:
        return [_to_countdown(row) for row in await self._all(_RUNNING_SQL, {"session_id": session_id})]

    async def _one(self, sql: str, parameters: dict) -> tuple | None:
        async with self._db.execute(sql, parameters) as cursor:
            return await cursor.fetchone()

    async def _all(self, sql: str, parameters: dict) -> list[tuple]:
        async with self._db.execute(sql, parameters) as cursor:
            return list(await cursor.fetchall())


def _to_session(row: tuple) -> SessionCard:
    session_id, guild_id, channel_id, moderator_id, started_by, started_at, ended_at, ended_by = row
    return SessionCard(
        session_id=session_id,
        guild_id=guild_id,
        channel_id=channel_id,
        moderator_id=moderator_id,
        started_by=started_by,
        started_at=_utc(started_at),
        ended_at=_utc(ended_at) if ended_at is not None else None,
        ended_by=ended_by,
    )


def _to_countdown(row: tuple) -> CountdownCard:
    countdown_id, session_id, guild_id, channel_id, user_id, started_at, deadline, status = row
    return CountdownCard(
        countdown_id=countdown_id,
        session_id=session_id,
        guild_id=guild_id,
        channel_id=channel_id,
        user_id=user_id,
        started_at=_utc(started_at),
        deadline=_utc(deadline),
        status=CountdownStatus(status),
    )


def _utc(text: str) -> datetime:
    """SQLite keeps times as text in UTC: '2026-12-22 09:30:00' from CURRENT_TIMESTAMP, with microseconds from SQLAlchemy."""
    return datetime.fromisoformat(text).replace(tzinfo=UTC)
