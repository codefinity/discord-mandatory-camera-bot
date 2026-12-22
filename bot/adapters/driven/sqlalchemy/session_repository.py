"""Stores camera sessions with the SQLAlchemy ORM (write side; driven adapter for the SessionRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import is_unique_violation
from bot.adapters.driven.sqlalchemy.models import SessionRow
from bot.core.domain.session import NewSession, Session
from bot.core.ports.driven.session_repository import SessionRepository


class SqlAlchemySessionRepository(SessionRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, session: NewSession) -> int | None:
        row = SessionRow(
            guild_id=session.guild_id,
            channel_id=session.channel_id,
            moderator_id=session.started_by,
            started_by=session.started_by,
        )  # started_at is filled in by the database default.
        try:
            async with self._sessions.begin() as db:
                db.add(row)
                await db.flush()  # assigns the ID, or breaks ux_sessions_active_channel
                return row.id
        except IntegrityError as error:
            if not is_unique_violation(error):
                raise
            return None  # The channel already has an active session.

    async def get(self, session_id: int) -> Session | None:
        async with self._sessions() as db:
            row = await db.get(SessionRow, session_id)
            return _to_session(row) if row is not None else None

    async def active_in(self, channel_id: int) -> Session | None:
        statement = select(SessionRow).where(SessionRow.channel_id == channel_id, SessionRow.ended_at.is_(None))
        async with self._sessions() as db:
            row = (await db.scalars(statement)).first()
            return _to_session(row) if row is not None else None

    async def all_active(self) -> list[Session]:
        statement = select(SessionRow).where(SessionRow.ended_at.is_(None)).order_by(SessionRow.id)
        async with self._sessions() as db:
            return [_to_session(row) for row in await db.scalars(statement)]

    async def transfer(self, session_id: int, *, from_id: int, to_id: int) -> bool:
        # The WHERE makes the check and the change one step, so of two
        # transfers at once, only the first succeeds.
        statement = (
            update(SessionRow)
            .where(SessionRow.id == session_id, SessionRow.moderator_id == from_id, SessionRow.ended_at.is_(None))
            .values(moderator_id=to_id)
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as db:
            return (await db.execute(statement)).rowcount == 1

    async def end(self, session_id: int, *, ended_by: int | None) -> bool:
        statement = (
            update(SessionRow)
            .where(SessionRow.id == session_id, SessionRow.ended_at.is_(None))
            .values(ended_at=func.current_timestamp(), ended_by=ended_by)
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as db:
            return (await db.execute(statement)).rowcount == 1


def _to_session(row: SessionRow) -> Session:
    return Session(
        session_id=row.id,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        moderator_id=row.moderator_id,
        started_by=row.started_by,
        is_active=row.ended_at is None,
    )
