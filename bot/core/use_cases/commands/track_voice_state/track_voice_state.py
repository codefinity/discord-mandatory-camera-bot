"""Discord's voice updates: members join, leave or move, and turn their camera on or off, during a session."""

from collections.abc import Callable
from datetime import datetime, timedelta

from bot.core.domain.session import CAMERA_GRACE_PERIOD, CountdownStatus, utc_now
from bot.core.ports.driven.chat_platform import ChatPlatform, DisconnectReason
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.camera import TrackVoiceStateRequest, TrackVoiceStateUseCase
from bot.core.use_cases.enforcement import close_countdown, end_session, people, start_countdown


class TrackVoiceState(TrackVoiceStateUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        bans: SessionBans,
        now: Callable[[], datetime] = utc_now,
        grace: timedelta = CAMERA_GRACE_PERIOD,
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._bans = bans
        self._now = now
        self._grace = grace

    async def execute(self, request: TrackVoiceStateRequest) -> int | None:
        if request.previous_channel_id is not None and request.previous_channel_id != request.channel_id:
            await self._left(request.previous_channel_id, request.user_id)
        if request.channel_id is None or request.is_bot:
            return None

        session = await self._sessions.active_in(request.channel_id)
        if session is None:
            return None
        if await self._bans.is_banned(session_id=session.session_id, user_id=request.user_id):
            # Their leaving comes back as another voice update.
            await self._platform.disconnect(
                channel_id=request.channel_id, user_id=request.user_id, reason=DisconnectReason.BANNED
            )
            return None
        if request.camera_on:
            await close_countdown(
                self._countdowns,
                session_id=session.session_id,
                user_id=request.user_id,
                status=CountdownStatus.CAMERA_ON,
            )
            return None
        # Joined with the camera off, or turned it off. A countdown that is
        # already running (say they moved out and back in) isn't restarted.
        return await start_countdown(
            self._countdowns,
            session_id=session.session_id,
            user_id=request.user_id,
            now=self._now(),
            grace=self._grace,
        )

    async def _left(self, channel_id: int, user_id: int) -> None:
        """The member left the channel, or moved out of it."""
        session = await self._sessions.active_in(channel_id)
        if session is None:
            return
        await close_countdown(
            self._countdowns, session_id=session.session_id, user_id=user_id, status=CountdownStatus.LEFT
        )
        # The session lasts while people are in the call. Without this, the
        # next people to use the channel, maybe the next day, would find
        # cameras mandatory with no one there to moderate.
        if not people(await self._platform.voice_members(channel_id)):
            await end_session(self._sessions, self._countdowns, session.session_id, ended_by=None)
