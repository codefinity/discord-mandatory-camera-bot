"""/camera start: a member with an allowed role makes cameras mandatory in a voice channel, and moderates it."""

from collections.abc import Callable
from datetime import datetime, timedelta

from bot.core.domain.errors import SessionAlreadyRunning
from bot.core.domain.session import CAMERA_GRACE_PERIOD, NewSession, utc_now
from bot.core.ports.driven.chat_platform import ChatPlatform
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.session import StartSessionRequest, StartSessionUseCase
from bot.core.use_cases.access import require_allowed, require_bot_permissions, require_voice_channel
from bot.core.use_cases.enforcement import people, start_countdown


class StartSession(StartSessionUseCase):
    def __init__(
        self,
        *,
        platform: ChatPlatform,
        sessions: SessionRepository,
        countdowns: CountdownRepository,
        allowed_role_ids: frozenset[int],
        now: Callable[[], datetime] = utc_now,
        grace: timedelta = CAMERA_GRACE_PERIOD,
    ) -> None:
        self._platform = platform
        self._sessions = sessions
        self._countdowns = countdowns
        self._allowed_role_ids = allowed_role_ids
        # Tests pass a clock they control, and a shorter grace period.
        self._now = now
        self._grace = grace

    async def execute(self, request: StartSessionRequest) -> int:
        channel = await require_voice_channel(self._platform, request.channel_id)
        await require_allowed(self._platform, self._allowed_role_ids, channel=channel, user_id=request.actor_id)
        # Without these, the bot could neither show the timers nor disconnect
        # anyone: better to refuse now than to fail at the first deadline.
        require_bot_permissions(channel)

        session_id = await self._sessions.add(
            NewSession(guild_id=channel.guild_id, channel_id=channel.channel_id, started_by=request.actor_id)
        )
        if session_id is None:
            raise SessionAlreadyRunning

        # Everyone already in the channel with their camera off gets the same
        # grace as someone who joins later. The moderator too: the rule is for
        # everyone in the channel.
        now = self._now()
        for member in people(await self._platform.voice_members(channel.channel_id)).values():
            if not member.camera_on:
                await start_countdown(
                    self._countdowns, session_id=session_id, user_id=member.user_id, now=now, grace=self._grace
                )
        return session_id
