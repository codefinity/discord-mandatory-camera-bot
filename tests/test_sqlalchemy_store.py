"""The write side (SQLAlchemy) against a real SQLite file."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from bot.adapters.driven.sqlalchemy.countdown_repository import SqlAlchemyCountdownRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.moderation_log import SqlAlchemyModerationLog
from bot.adapters.driven.sqlalchemy.session_bans import SqlAlchemySessionBans
from bot.adapters.driven.sqlalchemy.session_repository import SqlAlchemySessionRepository
from bot.core.domain.session import Countdown, CountdownStatus, ModerationAction, NewCountdown, NewSession, Session

GUILD_ID = 1234567890123456789  # realistic 19-digit Discord IDs
CHANNEL_ID = 1234567890123456790
OTHER_CHANNEL_ID = 1234567890123456791
HOST_ID = 1234567890123456792
COHOST_ID = 1234567890123456793
MEMBER_ID = 1234567890123456794
NOW = datetime(2026, 12, 22, 9, 0, 0, 123456, tzinfo=UTC)


def rows(path, sql):
    with sqlite3.connect(path) as db:
        return db.execute(sql).fetchall()


class Store:
    """The write side's four repositories over one database, as main.py wires them."""

    def __init__(self, database: Database) -> None:
        self.sessions = SqlAlchemySessionRepository(database.sessions)
        self.countdowns = SqlAlchemyCountdownRepository(database.sessions)
        self.bans = SqlAlchemySessionBans(database.sessions)
        self.log = SqlAlchemyModerationLog(database.sessions)

    async def start(self, channel_id=CHANNEL_ID, started_by=HOST_ID) -> int:
        session_id = await self.sessions.add(NewSession(guild_id=GUILD_ID, channel_id=channel_id, started_by=started_by))
        assert session_id is not None
        return session_id

    async def countdown(self, session_id, user_id=MEMBER_ID, now=NOW) -> int | None:
        return await self.countdowns.start(
            NewCountdown.starting(session_id=session_id, user_id=user_id, now=now, grace=timedelta(seconds=30))
        )


def scenario(path, steps):
    """Run steps(store) against the database file, and return what it returns."""

    async def run():
        database = await Database.open(path)
        try:
            return await steps(Store(database))
        finally:
            await database.close()

    return asyncio.run(run())


# --- Sessions -----------------------------------------------------------------------


def test_add_saves_an_active_session_moderated_by_its_starter(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        session_id = await store.start()
        return session_id, await store.sessions.get(session_id), await store.sessions.active_in(CHANNEL_ID)

    session_id, saved, active = scenario(path, steps)

    assert saved == active == Session(
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        moderator_id=HOST_ID,
        started_by=HOST_ID,
        is_active=True,
    )
    [(started_at, ended_at)] = rows(path, "SELECT started_at, ended_at FROM sessions")
    assert started_at is not None and ended_at is None


def test_a_channel_has_one_active_session_at_a_time(tmp_path):
    async def steps(store):
        first = await store.start()
        second = await store.sessions.add(NewSession(guild_id=GUILD_ID, channel_id=CHANNEL_ID, started_by=COHOST_ID))
        elsewhere = await store.start(OTHER_CHANNEL_ID)
        ended = await store.sessions.end(first, ended_by=HOST_ID)
        again = await store.sessions.end(first, ended_by=HOST_ID)
        after = await store.start()
        return first, second, elsewhere, ended, again, after, await store.sessions.all_active()

    first, second, elsewhere, ended, again, after, active = scenario(tmp_path / "bot.db", steps)

    assert second is None
    assert (ended, again) == (True, False)
    assert after not in (None, first)
    assert [session.session_id for session in active] == [elsewhere, after]


def test_end_records_who_ended_it(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        by_host = await store.start()
        await store.sessions.end(by_host, ended_by=HOST_ID)
        by_bot = await store.start()
        await store.sessions.end(by_bot, ended_by=None)
        return await store.sessions.get(by_host), await store.sessions.active_in(CHANNEL_ID)

    ended, active = scenario(path, steps)

    assert ended.is_active is False and active is None
    assert [(by, at is not None) for by, at in rows(path, "SELECT ended_by, ended_at FROM sessions ORDER BY id")] == [
        (HOST_ID, True),
        (None, True),
    ]


def test_transfer_needs_the_current_moderator_and_an_active_session(tmp_path):
    async def steps(store):
        session_id = await store.start()
        wrong = await store.sessions.transfer(session_id, from_id=COHOST_ID, to_id=MEMBER_ID)
        done = await store.sessions.transfer(session_id, from_id=HOST_ID, to_id=COHOST_ID)
        stale = await store.sessions.transfer(session_id, from_id=HOST_ID, to_id=MEMBER_ID)  # the loser of a race
        moderator = (await store.sessions.get(session_id)).moderator_id
        await store.sessions.end(session_id, ended_by=COHOST_ID)
        ended = await store.sessions.transfer(session_id, from_id=COHOST_ID, to_id=HOST_ID)
        return wrong, done, stale, moderator, ended

    assert scenario(tmp_path / "bot.db", steps) == (False, True, False, COHOST_ID, False)


def test_get_returns_none_for_an_unknown_session(tmp_path):
    async def steps(store):
        return await store.sessions.get(404), await store.sessions.active_in(CHANNEL_ID)

    assert scenario(tmp_path / "bot.db", steps) == (None, None)


# --- Countdowns ---------------------------------------------------------------------


def test_a_countdown_keeps_its_times_in_utc(tmp_path):
    async def steps(store):
        session_id = await store.start()
        countdown_id = await store.countdown(session_id)
        return session_id, countdown_id, await store.countdowns.get(countdown_id)

    session_id, countdown_id, saved = scenario(tmp_path / "bot.db", steps)

    assert saved == Countdown(
        countdown_id=countdown_id,
        session_id=session_id,
        user_id=MEMBER_ID,
        started_at=NOW,
        deadline=NOW + timedelta(seconds=30),
        status=CountdownStatus.RUNNING,
    )


def test_a_member_has_one_running_countdown_per_session(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        session_id = await store.start()
        first = await store.countdown(session_id)
        second = await store.countdown(session_id)
        other = await store.countdown(session_id, user_id=COHOST_ID)
        closed = await store.countdowns.close(first, CountdownStatus.CAMERA_ON)
        closed_again = await store.countdowns.close(first, CountdownStatus.DISCONNECTED)
        third = await store.countdown(session_id)
        return (
            first,
            second,
            other,
            closed,
            closed_again,
            third,
            await store.countdowns.running_for(session_id, MEMBER_ID),
            await store.countdowns.running_in(session_id),
        )

    first, second, other, closed, closed_again, third, running_for, running_in = scenario(path, steps)

    assert second is None
    assert (closed, closed_again) == (True, False)
    assert running_for.countdown_id == third
    assert [c.countdown_id for c in running_in] == [other, third]
    assert rows(path, "SELECT status, closed_at IS NOT NULL FROM camera_countdowns ORDER BY id") == [
        ("camera_on", 1),
        ("running", 0),
        ("running", 0),
    ]


def test_close_running_closes_only_that_sessions_running_countdowns(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        session_id = await store.start()
        other_session_id = await store.start(OTHER_CHANNEL_ID)
        left = await store.countdown(session_id, user_id=COHOST_ID)
        await store.countdowns.close(left, CountdownStatus.LEFT)
        await store.countdown(session_id)
        await store.countdown(other_session_id)
        await store.countdowns.close_running(session_id, CountdownStatus.ENDED)

    scenario(path, steps)

    assert rows(path, "SELECT session_id, status FROM camera_countdowns ORDER BY id") == [
        (1, "left"),
        (1, "ended"),
        (2, "running"),
    ]


def test_a_countdown_for_a_session_that_does_not_exist_is_a_bug_not_a_duplicate(tmp_path):
    async def steps(store):
        await store.countdown(404)

    with pytest.raises(IntegrityError):
        scenario(tmp_path / "bot.db", steps)


def test_the_database_refuses_a_deadline_before_the_start(tmp_path):
    async def steps(store):
        session_id = await store.start()
        await store.countdowns.start(NewCountdown(session_id, MEMBER_ID, started_at=NOW, deadline=NOW))

    with pytest.raises(IntegrityError):
        scenario(tmp_path / "bot.db", steps)


# --- Bans and the moderation log ---------------------------------------------------


def test_bans_in_force_and_lifted(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        session_id = await store.start()
        other_session_id = await store.start(OTHER_CHANNEL_ID)
        results = [
            await store.bans.ban(session_id=session_id, user_id=MEMBER_ID, banned_by=HOST_ID),
            await store.bans.ban(session_id=session_id, user_id=MEMBER_ID, banned_by=HOST_ID),  # already
            await store.bans.is_banned(session_id=session_id, user_id=MEMBER_ID),
            await store.bans.is_banned(session_id=other_session_id, user_id=MEMBER_ID),  # another session
            await store.bans.lift(session_id=session_id, user_id=MEMBER_ID, lifted_by=COHOST_ID),
            await store.bans.lift(session_id=session_id, user_id=MEMBER_ID, lifted_by=COHOST_ID),  # not banned
            await store.bans.is_banned(session_id=session_id, user_id=MEMBER_ID),
            await store.bans.ban(session_id=session_id, user_id=MEMBER_ID, banned_by=HOST_ID),  # again, after the lift
        ]
        return results

    assert scenario(path, steps) == [True, False, True, False, True, False, False, True]
    assert rows(path, "SELECT banned_by, lifted_by FROM session_bans ORDER BY id") == [
        (HOST_ID, COHOST_ID),
        (HOST_ID, None),
    ]


def test_the_moderation_log_keeps_every_action(tmp_path):
    path = tmp_path / "bot.db"

    async def steps(store):
        session_id = await store.start()
        await store.log.record(
            session_id=session_id, action=ModerationAction.KICK, actor_id=HOST_ID, target_id=MEMBER_ID
        )
        await store.log.record(
            session_id=session_id, action=ModerationAction.TRANSFER, actor_id=HOST_ID, target_id=COHOST_ID
        )

    scenario(path, steps)

    assert rows(path, "SELECT action, actor_id, target_id, acted_at IS NOT NULL FROM moderation_actions") == [
        ("kick", HOST_ID, MEMBER_ID, 1),
        ("transfer", HOST_ID, COHOST_ID, 1),
    ]


def test_opening_twice_keeps_the_data(tmp_path):
    path = tmp_path / "bot.db"

    async def first(store):
        return await store.start()

    async def second(store):
        return await store.sessions.active_in(CHANNEL_ID)

    session_id = scenario(path, first)
    assert scenario(path, second).session_id == session_id
