"""The read side (plain SQL) against tables that the write side (SQLAlchemy) created and filled.

This also checks that the read side's SQL still matches the schema in
adapters/driven/sqlalchemy/models.py.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from bot.adapters.driven.sqlalchemy.countdown_repository import SqlAlchemyCountdownRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.moderation_log import SqlAlchemyModerationLog
from bot.adapters.driven.sqlalchemy.session_bans import SqlAlchemySessionBans
from bot.adapters.driven.sqlalchemy.session_repository import SqlAlchemySessionRepository
from bot.adapters.driven.sqlite.session_reader import SqliteSessionReader
from bot.core.domain.session import CountdownStatus, ModerationAction, NewCountdown, NewSession
from bot.core.ports.driving.queries.camera import CountdownCard

GUILD_ID = 1234567890123456789
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
HOST_ID = 1234567890123456792
COHOST_ID = 1234567890123456793
MEMBER_ID = 1234567890123456794
OTHER_MEMBER_ID = 1234567890123456795
NOW = datetime(2026, 12, 22, 9, 0, 0, 500000, tzinfo=UTC)


class Write:
    def __init__(self, database: Database) -> None:
        self.sessions = SqlAlchemySessionRepository(database.sessions)
        self.countdowns = SqlAlchemyCountdownRepository(database.sessions)
        self.bans = SqlAlchemySessionBans(database.sessions)
        self.log = SqlAlchemyModerationLog(database.sessions)

    async def start(self, channel_id=CHANNEL_ID) -> int:
        return await self.sessions.add(NewSession(guild_id=GUILD_ID, channel_id=channel_id, started_by=HOST_ID))

    async def countdown(self, session_id, user_id, *, after=0) -> int:
        start = NOW + timedelta(seconds=after)
        return await self.countdowns.start(
            NewCountdown.starting(session_id=session_id, user_id=user_id, now=start, grace=timedelta(seconds=30))
        )


def run_with_reader(path, steps):
    """Fill the database through the write side, then run steps(write, reader)."""

    async def run():
        database = await Database.open(path)
        reader = await SqliteSessionReader.open(path)
        try:
            return await steps(Write(database), reader)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


def test_get_session_shows_it_active_then_ended(tmp_path):
    async def steps(write, reader):
        session_id = await write.start()
        await write.sessions.transfer(session_id, from_id=HOST_ID, to_id=COHOST_ID)
        active = await reader.get_session(session_id)
        await write.sessions.end(session_id, ended_by=COHOST_ID)
        return active, await reader.get_session(session_id), await reader.get_session(404)

    active, ended, unknown = run_with_reader(tmp_path / "bot.db", steps)

    assert unknown is None
    assert (active.guild_id, active.channel_id, active.moderator_id, active.started_by) == (
        GUILD_ID,
        CHANNEL_ID,
        COHOST_ID,
        HOST_ID,
    )
    assert active.started_at.tzinfo is UTC
    assert abs(active.started_at - datetime.now(UTC)) < timedelta(minutes=1)  # the database's CURRENT_TIMESTAMP
    assert (active.ended_at, active.ended_by) == (None, None)
    assert ended.ended_by == COHOST_ID and ended.ended_at.tzinfo is UTC


def test_get_countdown_shows_it_with_its_sessions_channel(tmp_path):
    async def steps(write, reader):
        session_id = await write.start()
        countdown_id = await write.countdown(session_id, MEMBER_ID)
        running = await reader.get_countdown(countdown_id)
        await write.countdowns.close(countdown_id, CountdownStatus.DISCONNECTED)
        return session_id, countdown_id, running, await reader.get_countdown(countdown_id), await reader.get_countdown(404)

    session_id, countdown_id, running, closed, unknown = run_with_reader(tmp_path / "bot.db", steps)

    assert running == CountdownCard(
        countdown_id=countdown_id,
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        user_id=MEMBER_ID,
        started_at=NOW,
        deadline=NOW + timedelta(seconds=30),
        status=CountdownStatus.RUNNING,
    )
    assert closed.status is CountdownStatus.DISCONNECTED
    assert unknown is None


def test_running_countdowns_soonest_deadline_first(tmp_path):
    async def steps(write, reader):
        session_id = await write.start()
        other_session_id = await write.start(OTHER_CHANNEL_ID)
        later = await write.countdown(session_id, MEMBER_ID, after=5)
        sooner = await write.countdown(other_session_id, MEMBER_ID, after=1)
        closed = await write.countdown(session_id, OTHER_MEMBER_ID)
        await write.countdowns.close(closed, CountdownStatus.CAMERA_ON)
        every = await reader.running_countdowns()
        one = await reader.running_countdowns(session_id)
        return later, sooner, every, one

    later, sooner, every, one = run_with_reader(tmp_path / "bot.db", steps)

    assert [c.countdown_id for c in every] == [sooner, later]
    assert [c.countdown_id for c in one] == [later]


def test_status_in_shows_the_running_session_with_its_countdowns_bans_and_tallies(tmp_path):
    async def steps(write, reader):
        nothing = await reader.status_in(CHANNEL_ID)
        session_id = await write.start()
        await write.countdown(session_id, MEMBER_ID, after=2)
        disconnected = await write.countdown(session_id, OTHER_MEMBER_ID)
        await write.countdowns.close(disconnected, CountdownStatus.DISCONNECTED)
        await write.bans.ban(session_id=session_id, user_id=OTHER_MEMBER_ID, banned_by=HOST_ID)
        await write.bans.ban(session_id=session_id, user_id=COHOST_ID, banned_by=HOST_ID)
        await write.bans.lift(session_id=session_id, user_id=COHOST_ID, lifted_by=HOST_ID)
        for action in (ModerationAction.KICK, ModerationAction.KICK, ModerationAction.BAN):
            await write.log.record(session_id=session_id, action=action, actor_id=HOST_ID, target_id=OTHER_MEMBER_ID)
        status = await reader.status_in(CHANNEL_ID)
        elsewhere = await reader.status_in(OTHER_CHANNEL_ID)
        await write.sessions.end(session_id, ended_by=HOST_ID)
        return nothing, status, elsewhere, await reader.status_in(CHANNEL_ID)

    nothing, status, elsewhere, after_end = run_with_reader(tmp_path / "bot.db", steps)

    assert (nothing, elsewhere, after_end) == (None, None, None)
    assert status.session.moderator_id == HOST_ID
    assert [c.user_id for c in status.countdowns] == [MEMBER_ID]
    assert [(b.user_id, b.banned_by) for b in status.banned] == [(OTHER_MEMBER_ID, HOST_ID)]
    assert status.banned[0].banned_at.tzinfo is UTC
    assert (status.kicks, status.disconnects) == (2, 1)


def test_the_read_side_cannot_write(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(write, reader):
        await write.start()
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await reader._db.execute("DELETE FROM sessions")

    run_with_reader(path, steps)
