"""/camera status: the channel's session, who is on a countdown, and who is banned, for members with an allowed role."""

from bot.core.domain.errors import NoSession
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driving.queries.session import GetSessionStatusRequest, GetSessionStatusUseCase, SessionStatus
from bot.core.use_cases.access import require_allowed, require_voice_channel


class GetSessionStatus(GetSessionStatusUseCase):
    def __init__(self, *, platform: ChatPlatform, reader: SessionReader, allowed_role_ids: frozenset[int]) -> None:
        self._platform = platform
        self._reader = reader
        self._allowed_role_ids = allowed_role_ids

    async def execute(self, request: GetSessionStatusRequest) -> SessionStatus:
        channel = await require_voice_channel(self._platform, request.channel_id)
        await require_allowed(self._platform, self._allowed_role_ids, channel=channel, user_id=request.actor_id)
        status = await self._reader.status_in(channel.channel_id)
        if status is None:
            raise NoSession
        return status
