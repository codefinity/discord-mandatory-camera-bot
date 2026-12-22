"""/camera stop: the moderator ends the session, and cameras are no longer mandatory in the channel."""

from bot.core.domain.errors import NoSession
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.session import EndSessionRequest, EndSessionUseCase
from bot.core.use_cases.access import require_moderated_session
from bot.core.use_cases.enforcement import end_session


class EndSession(EndSessionUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        allowed_role_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: EndSessionRequest) -> int:
        _, session = await require_moderated_session(
            self._platform,
            self._sessions,
            self._allowed_role_ids,
            channel_id=request.channel_id,
            actor_id=request.actor_id,
        )
        if not await end_session(self._sessions, self._countdowns, session.session_id, ended_by=request.actor_id):
            raise NoSession  # It ended in the meantime, because everyone left.
        return session.session_id
