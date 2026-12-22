"""Stores who is banned from each session with the SQLAlchemy ORM (write side; driven adapter for the SessionBans port)."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import is_unique_violation
from bot.adapters.driven.sqlalchemy.models import SessionBanRow
from bot.core.ports.driven.session_bans import SessionBans


class SqlAlchemySessionBans(SessionBans):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def ban(self, *, session_id: int, user_id: int, banned_by: int) -> bool:
        try:
            async with self._sessions.begin() as db:
                # banned_at is filled in by the database default.
                db.add(SessionBanRow(session_id=session_id, user_id=user_id, banned_by=banned_by))
                await db.flush()  # breaks ux_session_bans_in_force if they are already banned
                return True
        except IntegrityError as error:
            if not is_unique_violation(error):
                raise
            return False

    async def lift(self, *, session_id: int, user_id: int, lifted_by: int) -> bool:
        # The row stays, with who lifted the ban and when.
        statement = (
            update(SessionBanRow)
            .where(
                SessionBanRow.session_id == session_id,
                SessionBanRow.user_id == user_id,
                SessionBanRow.lifted_at.is_(None),
            )
            .values(lifted_by=lifted_by, lifted_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as db:
            return (await db.execute(statement)).rowcount == 1

    async def is_banned(self, *, session_id: int, user_id: int) -> bool:
        statement = select(SessionBanRow.id).where(
            SessionBanRow.session_id == session_id,
            SessionBanRow.user_id == user_id,
            SessionBanRow.lifted_at.is_(None),
        )
        async with self._sessions() as db:
            return (await db.scalars(statement)).first() is not None
