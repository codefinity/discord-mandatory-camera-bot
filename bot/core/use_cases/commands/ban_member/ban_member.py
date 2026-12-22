"""/camera ban: the moderator keeps a member out of the session's voice channel until the session ends."""

from bot.core.domain.errors import AlreadyBanned, BotLacksPermissions
from bot.core.domain.session import CountdownStatus, ModerationAction, require_someone_else
from bot.core.ports.driven.chat_platform import MOVE_MEMBERS, ChatPlatform, DisconnectReason, Disconnection
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.moderation import BanMemberRequest, BanMemberUseCase
from bot.core.use_cases.access import require_moderated_session
from bot.core.use_cases.enforcement import close_countdown


class BanMember(BanMemberUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        bans: SessionBans,
        moderation_log: ModerationLog,
        allowed_role_ids: frozenset[int],
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._bans = bans
        self._log = moderation_log
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: BanMemberRequest) -> None:
        channel, session = await require_moderated_session(
            self._platform,
            self._sessions,
            self._allowed_role_ids,
            channel_id=request.channel_id,
            actor_id=request.actor_id,
        )
        require_someone_else(request.actor_id, request.target_id)

        # The ban is saved first, so that if they rejoin while they are being
        # disconnected, the voice update finds it. A member need not be
        # connected to be banned.
        if not await self._bans.ban(
            session_id=session.session_id, user_id=request.target_id, banned_by=request.actor_id
        ):
            raise AlreadyBanned
        await self._log.record(
            session_id=session.session_id,
            action=ModerationAction.BAN,
            actor_id=request.actor_id,
            target_id=request.target_id,
        )

        disconnection = await self._platform.disconnect(
            channel_id=channel.channel_id, user_id=request.target_id, reason=DisconnectReason.BANNED
        )
        if disconnection is Disconnection.FORBIDDEN:
            # The ban stands; the moderator learns why they are still there.
            raise BotLacksPermissions((MOVE_MEMBERS,))
        await close_countdown(
            self._countdowns, session_id=session.session_id, user_id=request.target_id, status=CountdownStatus.LEFT
        )
