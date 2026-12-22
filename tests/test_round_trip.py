"""The use cases, wired as main.py wires them, over the real database (both sides) and a fake Discord."""

import asyncio

from bot.adapters.driven.sqlalchemy.countdown_repository import SqlAlchemyCountdownRepository
from bot.adapters.driven.sqlalchemy.database import Database
from bot.adapters.driven.sqlalchemy.moderation_log import SqlAlchemyModerationLog
from bot.adapters.driven.sqlalchemy.session_bans import SqlAlchemySessionBans
from bot.adapters.driven.sqlalchemy.session_repository import SqlAlchemySessionRepository
from bot.adapters.driven.sqlite.session_reader import SqliteSessionReader
from bot.core.domain.session import CountdownStatus
from bot.core.ports.driven.chat_platform import DisconnectReason
from bot.core.ports.driving.commands.camera import ExpireCountdownRequest, TrackVoiceStateRequest
from bot.core.ports.driving.commands.moderation import BanMemberRequest, KickMemberRequest
from bot.core.ports.driving.commands.session import (
    EndSessionRequest,
    StartSessionRequest,
    TransferModerationRequest,
)
from bot.core.ports.driving.queries.camera import GetCountdownRequest, ListRunningCountdownsRequest
from bot.core.ports.driving.queries.session import GetSessionStatusRequest
from main import build_use_cases
from tests.fakes import (
    ALLOWED_ROLE_IDS,
    CHANNEL_ID,
    COHOST_ID,
    GRACE,
    GUILD_ID,
    HOST_ID,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    FakeChatPlatform,
    FakeClock,
)


def with_database(path, steps):
    async def run():
        database = await Database.open(path)
        reader = await SqliteSessionReader.open(path)
        platform, clock = FakeChatPlatform(), FakeClock()
        use_cases = build_use_cases(
            platform=platform,
            sessions=SqlAlchemySessionRepository(database.sessions),
            countdowns=SqlAlchemyCountdownRepository(database.sessions),
            bans=SqlAlchemySessionBans(database.sessions),
            moderation_log=SqlAlchemyModerationLog(database.sessions),
            reader=reader,
            allowed_role_ids=ALLOWED_ROLE_IDS,
            now=clock,
            grace=GRACE,
        )
        try:
            return await steps(use_cases, platform, clock)
        finally:
            await reader.close()
            await database.close()

    return asyncio.run(run())


def test_a_whole_session(tmp_path):
    async def steps(use_cases, platform, clock):
        platform.join(HOST_ID, camera_on=True)
        platform.join(COHOST_ID, camera_on=True)
        platform.join(MEMBER_ID)
        session_id = await use_cases.start_session.execute(StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID))
        [member_countdown] = await use_cases.list_running_countdowns.execute(
            ListRunningCountdownsRequest(session_id=session_id)
        )

        # Someone joins with their camera off, then turns it on in time.
        platform.join(OTHER_MEMBER_ID)
        joined = await use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(GUILD_ID, OTHER_MEMBER_ID, False, CHANNEL_ID, None, camera_on=False)
        )
        platform.camera(OTHER_MEMBER_ID, True)
        await use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(GUILD_ID, OTHER_MEMBER_ID, False, CHANNEL_ID, CHANNEL_ID, camera_on=True)
        )

        # MEMBER's time runs out.
        clock.advance(30)
        await use_cases.expire_countdown.execute(ExpireCountdownRequest(member_countdown.countdown_id))
        expired = await use_cases.get_countdown.execute(GetCountdownRequest(member_countdown.countdown_id))
        turned_on = await use_cases.get_countdown.execute(GetCountdownRequest(joined))

        # The moderator kicks and bans, then hands over to COHOST, who ends the session.
        await use_cases.kick_member.execute(KickMemberRequest(HOST_ID, CHANNEL_ID, OTHER_MEMBER_ID))
        await use_cases.ban_member.execute(BanMemberRequest(HOST_ID, CHANNEL_ID, MEMBER_ID))
        await use_cases.transfer_moderation.execute(TransferModerationRequest(HOST_ID, CHANNEL_ID, COHOST_ID))
        status = await use_cases.get_session_status.execute(GetSessionStatusRequest(COHOST_ID, CHANNEL_ID))
        await use_cases.end_session.execute(EndSessionRequest(COHOST_ID, CHANNEL_ID))
        return session_id, expired, turned_on, status, platform.disconnections

    session_id, expired, turned_on, status, disconnections = with_database(tmp_path / "bot.db", steps)

    assert expired.status is CountdownStatus.DISCONNECTED
    assert turned_on.status is CountdownStatus.CAMERA_ON
    assert disconnections == [
        (CHANNEL_ID, MEMBER_ID, DisconnectReason.CAMERA_OFF),
        (CHANNEL_ID, OTHER_MEMBER_ID, DisconnectReason.KICKED),
    ]
    assert status.session.session_id == session_id
    assert status.session.moderator_id == COHOST_ID
    assert [ban.user_id for ban in status.banned] == [MEMBER_ID]
    assert (status.kicks, status.disconnects, status.countdowns) == (1, 1, ())
