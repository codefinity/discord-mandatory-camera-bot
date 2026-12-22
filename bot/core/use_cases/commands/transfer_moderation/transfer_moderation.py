"""/camera transfer: the moderator hands moderation to another member in the channel."""

from bot.core.domain.errors import NotInChannel, NotTheModerator, TargetIsABot, TargetLacksRole
from bot.core.domain.session import ModerationAction, require_someone_else
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.session import TransferModerationRequest, TransferModerationUseCase
from bot.core.use_cases.access import has_allowed_role, require_moderated_session


class TransferModeration(TransferModerationUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        moderation_log: ModerationLog,
        allowed_role_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._log = moderation_log
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: TransferModerationRequest) -> int:
        channel, session = await require_moderated_session(
            self._platform,
            self._sessions,
            self._allowed_role_ids,
            channel_id=request.channel_id,
            actor_id=request.actor_id,
        )
        require_someone_else(request.actor_id, request.target_id)

        # "A user in the channel": connected to the session's voice channel now.
        connected = {member.user_id: member for member in await self._platform.voice_members(channel.channel_id)}
        target = connected.get(request.target_id)
        if target is None:
            raise NotInChannel
        if target.is_bot:
            raise TargetIsABot
        # Only members with an allowed role may use the bot, and so moderate.
        if not await has_allowed_role(
            self._platform, self._allowed_role_ids, channel=channel, user_id=request.target_id
        ):
            raise TargetLacksRole

        # One step that checks the moderator again: of two transfers at once, the first wins.
        if not await self._sessions.transfer(session.session_id, from_id=request.actor_id, to_id=request.target_id):
            raise NotTheModerator
        await self._log.record(
            session_id=session.session_id,
            action=ModerationAction.TRANSFER,
            actor_id=request.actor_id,
            target_id=request.target_id,
        )
        return session.session_id
