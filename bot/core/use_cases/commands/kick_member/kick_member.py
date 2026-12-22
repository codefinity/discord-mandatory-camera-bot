"""/camera kick: the moderator disconnects a member from the session's voice channel. They may join again."""

from bot.core.domain.errors import BotLacksPermissions, NotInChannel
from bot.core.domain.session import CountdownStatus, ModerationAction, require_someone_else
from bot.core.ports.driven.chat_platform import MOVE_MEMBERS, ChatPlatform, DisconnectReason, Disconnection
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.moderation import KickMemberRequest, KickMemberUseCase
from bot.core.use_cases.access import require_moderated_session
from bot.core.use_cases.enforcement import close_countdown


class KickMember(KickMemberUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        moderation_log: ModerationLog,
        allowed_role_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._log = moderation_log
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: KickMemberRequest) -> None:
        channel, session = await require_moderated_session(
            self._platform,
            self._sessions,
            self._allowed_role_ids,
            channel_id=request.channel_id,
            actor_id=request.actor_id,
        )
        require_someone_else(request.actor_id, request.target_id)

        match await self._platform.disconnect(
            channel_id=channel.channel_id, user_id=request.target_id, reason=DisconnectReason.KICKED
        ):
            case Disconnection.NOT_CONNECTED:
                raise NotInChannel
            case Disconnection.FORBIDDEN:
                raise BotLacksPermissions((MOVE_MEMBERS,))
        # Discord's voice update will say they left, too; their timer stops now.
        await close_countdown(
            self._countdowns, session_id=session.session_id, user_id=request.target_id, status=CountdownStatus.LEFT
        )
        await self._log.record(
            session_id=session.session_id,
            action=ModerationAction.KICK,
            actor_id=request.actor_id,
            target_id=request.target_id,
        )
