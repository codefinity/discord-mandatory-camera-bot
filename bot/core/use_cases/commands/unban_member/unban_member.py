"""/camera unban: the moderator lets a banned member join the session's voice channel again."""

from bot.core.domain.errors import NotBanned
from bot.core.domain.session import ModerationAction, require_someone_else
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.moderation import UnbanMemberRequest, UnbanMemberUseCase
from bot.core.use_cases.access import require_moderated_session


class UnbanMember(UnbanMemberUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        bans: SessionBans,
        moderation_log: ModerationLog,
        allowed_role_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._bans = bans
        self._log = moderation_log
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: UnbanMemberRequest) -> None:
        _, session = await require_moderated_session(
            self._platform,
            self._sessions,
            self._allowed_role_ids,
            channel_id=request.channel_id,
            actor_id=request.actor_id,
        )
        require_someone_else(request.actor_id, request.target_id)
        if not await self._bans.lift(
            session_id=session.session_id, user_id=request.target_id, lifted_by=request.actor_id
        ):
            raise NotBanned
        await self._log.record(
            session_id=session.session_id,
            action=ModerationAction.UNBAN,
            actor_id=request.actor_id,
            target_id=request.target_id,
        )
