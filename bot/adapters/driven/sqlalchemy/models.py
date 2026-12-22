"""The database schema, as SQLAlchemy ORM models (write side).

The write side owns the schema: Database.open creates any missing table from
these models each time the bot starts. The read side (adapters/driven/sqlite/)
reads the same tables with plain SQL, so a change here must be made there too;
tests/test_sqlite_session_reader.py runs that SQL against these tables.

Discord IDs (snowflakes) are BIGINT: they fit in a signed 64-bit integer,
which is what both SQLite and Postgres use for BIGINT. Times are UTC. The
database sets the times of events (CURRENT_TIMESTAMP); a countdown's start
and deadline come from the core's clock, because the deadline is a rule.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from bot.core.domain.session import CountdownStatus, ModerationAction


def _one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(value.value) for value in values)})"


def _partial(condition: str) -> dict:
    """A WHERE for a partial index, in both SQLite and Postgres."""
    return {"sqlite_where": text(condition), "postgresql_where": text(condition)}


class Base(DeclarativeBase):
    pass


class SessionRow(Base):
    """One row per camera session: while it is active, cameras are mandatory in its voice channel."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guild_id: Mapped[int] = mapped_column(BigInteger)
    channel_id: Mapped[int] = mapped_column(BigInteger)  # the voice channel
    moderator_id: Mapped[int] = mapped_column(BigInteger)  # Discord user ID; the starter, until a transfer
    started_by: Mapped[int] = mapped_column(BigInteger)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)  # NULL while it is active
    ended_by: Mapped[int | None] = mapped_column(BigInteger)  # NULL if everyone left

    __table_args__ = (
        CheckConstraint("ended_at IS NOT NULL OR ended_by IS NULL", name="ck_sessions_ended_by"),
        # A voice channel has at most one active session. Two /camera start at
        # once: the second insert fails, and SessionAlreadyRunning is raised.
        Index("ux_sessions_active_channel", "channel_id", unique=True, **_partial("ended_at IS NULL")),
    )


class CountdownRow(Base):
    """A member's time to turn their camera on, and how it ended."""

    __tablename__ = "camera_countdowns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    user_id: Mapped[int] = mapped_column(BigInteger)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    deadline: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16))  # a CountdownStatus value
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)  # NULL while it is running

    __table_args__ = (
        CheckConstraint(_one_of("status", CountdownStatus), name="ck_camera_countdowns_status"),
        CheckConstraint("deadline > started_at", name="ck_camera_countdowns_deadline"),
        CheckConstraint(
            "(status = 'running' AND closed_at IS NULL) OR (status <> 'running' AND closed_at IS NOT NULL)",
            name="ck_camera_countdowns_closed",
        ),
        # A member has at most one running countdown in a session.
        Index(
            "ux_camera_countdowns_running", "session_id", "user_id", unique=True, **_partial("status = 'running'")
        ),
        # A session's countdowns, by status: the running ones, and the tallies.
        Index("ix_camera_countdowns_session_id_status", "session_id", "status"),
        # Every running countdown, after a restart.
        Index("ix_camera_countdowns_status", "status"),
    )


class SessionBanRow(Base):
    """A member banned from a session, and when the ban was lifted, if it was."""

    __tablename__ = "session_bans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    user_id: Mapped[int] = mapped_column(BigInteger)
    banned_by: Mapped[int] = mapped_column(BigInteger)
    banned_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())
    lifted_by: Mapped[int | None] = mapped_column(BigInteger)
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(
            "(lifted_by IS NULL AND lifted_at IS NULL) OR (lifted_by IS NOT NULL AND lifted_at IS NOT NULL)",
            name="ck_session_bans_lifted",
        ),
        # A member has at most one ban in force per session.
        Index("ux_session_bans_in_force", "session_id", "user_id", unique=True, **_partial("lifted_at IS NULL")),
    )


class ModerationActionRow(Base):
    """What a session's moderator did, to whom, and when."""

    __tablename__ = "moderation_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    action: Mapped[str] = mapped_column(String(16))  # a ModerationAction value
    actor_id: Mapped[int] = mapped_column(BigInteger)  # the moderator
    target_id: Mapped[int] = mapped_column(BigInteger)  # the member; for a transfer, the new moderator
    acted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.current_timestamp())

    __table_args__ = (
        CheckConstraint(_one_of("action", ModerationAction), name="ck_moderation_actions_action"),
        Index("ix_moderation_actions_session_id_action", "session_id", "action"),
    )
