"""A member's time runs out: the bot disconnects them if their camera is still off."""

from collections.abc import Callable
from datetime import datetime

from bot.core.domain.session import CountdownStatus, utc_now
from bot.core.ports.driven.chat_platform import ChatPlatform, DisconnectReason, Disconnection
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.camera import ExpireCountdownRequest, ExpireCountdownUseCase

_OUTCOME = {
    Disconnection.DONE: CountdownStatus.DISCONNECTED,
    Disconnection.NOT_CONNECTED: CountdownStatus.LEFT,
    Disconnection.FORBIDDEN: CountdownStatus.FAILED,
}


class ExpireCountdown(ExpireCountdownUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._now = now

    async def execute(self, request: ExpireCountdownRequest) -> None:
        countdown = await self._countdowns.get(request.countdown_id)
        if countdown is None or countdown.status is not CountdownStatus.RUNNING:
            return
        if not countdown.has_run_out(self._now()):
            return  # The timer woke early; it calls again at the deadline.

        session = await self._sessions.get(countdown.session_id)
        if session is None or not session.is_active:
            await self._countdowns.close(countdown.countdown_id, CountdownStatus.ENDED)
            return

        # Discord decides, not what the bot last heard: it may have missed an
        # update, and nobody with their camera on should ever be disconnected.
        connected = {member.user_id: member for member in await self._platform.voice_members(session.channel_id)}
        member = connected.get(countdown.user_id)
        if member is None:
            await self._countdowns.close(countdown.countdown_id, CountdownStatus.LEFT)
            return
        if member.camera_on:
            await self._countdowns.close(countdown.countdown_id, CountdownStatus.CAMERA_ON)
            return

        disconnection = await self._platform.disconnect(
            channel_id=session.channel_id, user_id=countdown.user_id, reason=DisconnectReason.CAMERA_OFF
        )
        await self._countdowns.close(countdown.countdown_id, _OUTCOME[disconnection])
