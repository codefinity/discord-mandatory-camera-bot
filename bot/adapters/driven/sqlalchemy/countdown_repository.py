"""Stores members' countdowns with the SQLAlchemy ORM (write side; driven adapter for the CountdownRepository port)."""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.database import from_column, is_unique_violation, to_column
from bot.adapters.driven.sqlalchemy.models import CountdownRow
from bot.core.domain.session import Countdown, CountdownStatus, NewCountdown
from bot.core.ports.driven.countdown_repository import CountdownRepository

_RUNNING = CountdownStatus.RUNNING.value


class SqlAlchemyCountdownRepository(CountdownRepository):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def start(self, countdown: NewCountdown) -> int | None:
        row = CountdownRow(
            session_id=countdown.session_id,
            user_id=countdown.user_id,
            started_at=to_column(countdown.started_at),
            deadline=to_column(countdown.deadline),
            status=_RUNNING,
        )
        try:
            async with self._sessions.begin() as db:
                db.add(row)
                await db.flush()  # assigns the ID, or breaks ux_camera_countdowns_running
                return row.id
        except IntegrityError as error:
            if not is_unique_violation(error):
                raise
            return None  # The member already has a running countdown in the session.

    async def get(self, countdown_id: int) -> Countdown | None:
        async with self._sessions() as db:
            row = await db.get(CountdownRow, countdown_id)
            return _to_countdown(row) if row is not None else None

    async def running_for(self, session_id: int, user_id: int) -> Countdown | None:
        statement = select(CountdownRow).where(
            CountdownRow.session_id == session_id, CountdownRow.user_id == user_id, CountdownRow.status == _RUNNING
        )
        async with self._sessions() as db:
            row = (await db.scalars(statement)).first()
            return _to_countdown(row) if row is not None else None

    async def running_in(self, session_id: int) -> list[Countdown]:
        statement = (
            select(CountdownRow)
            .where(CountdownRow.session_id == session_id, CountdownRow.status == _RUNNING)
            .order_by(CountdownRow.id)
        )
        async with self._sessions() as db:
            return [_to_countdown(row) for row in await db.scalars(statement)]

    async def close(self, countdown_id: int, status: CountdownStatus) -> bool:
        # Only a running countdown closes: of a camera turned on and a deadline
        # at the same moment, whichever comes first decides.
        statement = (
            update(CountdownRow)
            .where(CountdownRow.id == countdown_id, CountdownRow.status == _RUNNING)
            .values(status=status.value, closed_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as db:
            return (await db.execute(statement)).rowcount == 1

    async def close_running(self, session_id: int, status: CountdownStatus) -> None:
        statement = (
            update(CountdownRow)
            .where(CountdownRow.session_id == session_id, CountdownRow.status == _RUNNING)
            .values(status=status.value, closed_at=func.current_timestamp())
            .execution_options(synchronize_session=False)
        )
        async with self._sessions.begin() as db:
            await db.execute(statement)


def _to_countdown(row: CountdownRow) -> Countdown:
    return Countdown(
        countdown_id=row.id,
        session_id=row.session_id,
        user_id=row.user_id,
        started_at=from_column(row.started_at),
        deadline=from_column(row.deadline),
        status=CountdownStatus(row.status),
    )
