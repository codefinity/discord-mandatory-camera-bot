"""Records what each session's moderator did with the SQLAlchemy ORM (write side; driven adapter for the ModerationLog port)."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.adapters.driven.sqlalchemy.models import ModerationActionRow
from bot.core.domain.session import ModerationAction
from bot.core.ports.driven.moderation_log import ModerationLog


class SqlAlchemyModerationLog(ModerationLog):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(self, *, session_id: int, action: ModerationAction, actor_id: int, target_id: int) -> None:
        async with self._sessions.begin() as db:
            # acted_at is filled in by the database default.
            db.add(ModerationActionRow(session_id=session_id, action=action.value, actor_id=actor_id, target_id=target_id))
