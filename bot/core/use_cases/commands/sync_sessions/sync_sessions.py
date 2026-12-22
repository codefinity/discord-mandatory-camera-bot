"""After the bot (re)connects: bring the active sessions up to date with who is in their channels now."""

from collections.abc import Callable
from datetime import datetime, timedelta

from bot.core.domain.session import CAMERA_GRACE_PERIOD, CountdownStatus, Session, utc_now
from bot.core.ports.driven.chat_platform import ChatPlatform, DisconnectReason, Disconnection
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.commands.camera import SyncSessionsUseCase
from bot.core.use_cases.enforcement import close_countdown, end_session, people, start_countdown


class SyncSessions(SyncSessionsUseCase):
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

    async def execute(self) -> None:
        for session in await self._sessions.all_active():
            await self._sync(session)

    async def _sync(self, session: Session) -> None:
        channel = await self._platform.get_voice_channel(session.channel_id)
        present = people(await self._platform.voice_members(session.channel_id)) if channel is not None else {}
        if not present:
            # The channel was deleted, or everyone left while the bot was away.
            await end_session(self._sessions, self._countdowns, session.session_id, ended_by=None)
            return

        for countdown in await self._countdowns.running_in(session.session_id):
            member = present.get(countdown.user_id)
            if member is None:
                await self._countdowns.close(countdown.countdown_id, CountdownStatus.LEFT)
            elif member.camera_on:
                await self._countdowns.close(countdown.countdown_id, CountdownStatus.CAMERA_ON)

        now = self._now()
        for member in present.values():
            if await self._bans.is_banned(session_id=session.session_id, user_id=member.user_id):
                disconnection = await self._platform.disconnect(
                    channel_id=session.channel_id, user_id=member.user_id, reason=DisconnectReason.BANNED
                )
                if disconnection is not Disconnection.FORBIDDEN:
                    await close_countdown(
                        self._countdowns,
                        session_id=session.session_id,
                        user_id=member.user_id,
                        status=CountdownStatus.LEFT,
                    )
            elif not member.camera_on:
                # A countdown that kept running keeps its deadline; one that ran
                # out while the bot was away runs out as soon as its timer starts.
                await start_countdown(
                    self._countdowns,
                    session_id=session.session_id,
                    user_id=member.user_id,
                    now=now,
                    grace=self._grace,
                )
