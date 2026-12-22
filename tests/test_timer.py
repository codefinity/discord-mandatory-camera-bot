"""The visual timers, running for real on asyncio, with a grace period of a fraction of a second (no Discord)."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from bot.adapters.driving.discord.ui.timer import EXPIRY_ATTEMPTS, CountdownTimers
from bot.core.domain.session import CountdownStatus, utc_now
from bot.core.ports.driven.chat_platform import DisconnectReason
from bot.core.ports.driving.commands.camera import ExpireCountdownUseCase, TrackVoiceStateRequest
from bot.core.ports.driving.commands.session import StartSessionRequest
from bot.core.ports.driving.queries.camera import GetCountdownRequest, ListRunningCountdownsRequest
from main import build_use_cases
from tests.discord_fakes import FakeClient, FakeVoiceChat, http_error
from tests.fakes import ALLOWED_ROLE_IDS, CHANNEL_ID, GUILD_ID, HOST_ID, MEMBER_ID, FakeChatPlatform, FakeStore

GRACE = timedelta(seconds=0.4)
TICK = 0.05
WITHIN = 5.0  # seconds a test waits for the timers, at most


@pytest.fixture
def platform():
    platform = FakeChatPlatform()
    platform.join(HOST_ID, camera_on=True)
    platform.join(MEMBER_ID, camera_on=False)
    return platform


@pytest.fixture
def chat():
    return FakeVoiceChat(CHANNEL_ID)


@pytest.fixture
def client(platform, chat):
    """A client with the real use cases on the real clock, and real timers that tick fast."""
    store = FakeStore()
    use_cases = build_use_cases(
        platform=platform,
        sessions=store.sessions,
        countdowns=store.countdowns,
        bans=store.bans,
        moderation_log=store.moderation_log,
        reader=store.reader,
        allowed_role_ids=ALLOWED_ROLE_IDS,
        now=utc_now,
        grace=GRACE,
    )
    client = FakeClient(use_cases, chat)
    client.timers = CountdownTimers(client, tick=TICK, retry=TICK, outcome_seconds=0)
    return client


async def start_session(client) -> list[int]:
    """Start a session in CHANNEL, and start the timers, as /camera start does."""
    session_id = await client.use_cases.start_session.execute(StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID))
    countdowns = await client.use_cases.list_running_countdowns.execute(ListRunningCountdownsRequest(session_id=session_id))
    for countdown in countdowns:
        client.timers.track(countdown.countdown_id)
    return [countdown.countdown_id for countdown in countdowns]


async def finish(client) -> None:
    await asyncio.wait_for(client.timers.wait(), WITHIN)


def test_a_member_whose_camera_stays_off_sees_the_timer_and_is_disconnected(client, platform, chat):
    async def steps():
        [countdown_id] = await start_session(client)
        await finish(client)
        return await client.use_cases.get_countdown.execute(_request(countdown_id))

    countdown = asyncio.run(steps())

    assert countdown.status is CountdownStatus.DISCONNECTED
    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.CAMERA_OFF)]
    [card] = chat.sent
    assert card.content.startswith(f"<@{MEMBER_ID}>")
    assert [user.id for user in card.kwargs["allowed_mentions"].users] == [MEMBER_ID]  # notifies only them
    redraws, outcome = card.edits[:-1], card.edits[-1]
    assert redraws, "the bar is redrawn while the time runs"
    assert all(set(edit) == {"embed"} for edit in redraws)
    assert "Time's up" in outcome["embed"].title
    assert outcome["delete_after"] is None  # stays, for the moderator to see


def test_a_member_who_turns_their_camera_on_in_time_stays(client, platform, chat):
    async def steps():
        [countdown_id] = await start_session(client)
        await asyncio.sleep(GRACE.total_seconds() / 4)
        platform.camera(MEMBER_ID, True)
        await client.use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(GUILD_ID, MEMBER_ID, False, CHANNEL_ID, CHANNEL_ID, camera_on=True)
        )
        client.timers.refresh()  # as voice.track_voice_state does
        await finish(client)
        return await client.use_cases.get_countdown.execute(_request(countdown_id))

    countdown = asyncio.run(steps())

    assert countdown.status is CountdownStatus.CAMERA_ON
    assert platform.disconnections == []
    outcome = chat.sent[0].edits[-1]
    assert "Camera on" in outcome["embed"].title
    assert outcome["delete_after"] == 0  # removed after a while


def test_without_a_card_the_deadline_still_holds(client, platform, chat):
    chat.fail_with = http_error(403, "Missing Permissions")

    async def steps():
        await start_session(client)
        await finish(client)

    asyncio.run(steps())

    assert chat.sent == []
    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.CAMERA_OFF)]


def test_a_countdown_has_one_timer(client, chat):
    async def steps():
        [countdown_id] = await start_session(client)
        client.timers.track(countdown_id)
        client.timers.track(countdown_id)
        tracking = client.timers.tracking()
        await finish(client)
        return countdown_id, tracking

    countdown_id, tracking = asyncio.run(steps())

    assert tracking == {countdown_id}
    assert len(chat.sent) == 1


def test_a_closed_countdown_shows_no_timer(client, platform, chat):
    async def steps():
        session_id = await client.use_cases.start_session.execute(
            StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID)
        )
        [countdown] = await client.use_cases.list_running_countdowns.execute(
            ListRunningCountdownsRequest(session_id=session_id)
        )
        platform.leave(MEMBER_ID)
        await client.use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(GUILD_ID, MEMBER_ID, False, None, CHANNEL_ID, camera_on=False)
        )
        client.timers.track(countdown.countdown_id)  # too late: it has closed
        await finish(client)

    asyncio.run(steps())

    assert chat.sent == []
    assert platform.disconnections == []


def test_timers_stopped_before_they_start_are_forgotten(client, chat):
    async def steps():
        await start_session(client)
        client.timers.stop()  # before the timer's task has run at all
        await finish(client)
        return client.timers.tracking()

    assert asyncio.run(steps()) == frozenset()
    assert chat.sent == []


def test_stopping_the_timers_leaves_the_countdowns_running(client, platform):
    async def steps():
        [countdown_id] = await start_session(client)
        await asyncio.sleep(TICK)
        client.timers.stop()
        await finish(client)
        await asyncio.sleep(GRACE.total_seconds())
        return await client.use_cases.get_countdown.execute(_request(countdown_id))

    countdown = asyncio.run(steps())

    assert countdown.status is CountdownStatus.RUNNING  # it resumes at the next start
    assert platform.disconnections == []


def test_a_failing_deadline_is_tried_again_then_left_for_the_next_start(client, platform):
    class Failing(ExpireCountdownUseCase):
        calls = 0

        async def execute(self, request):
            Failing.calls += 1
            raise http_error()

    client.use_cases = replace(client.use_cases, expire_countdown=Failing())

    async def steps():
        await start_session(client)
        await finish(client)

    asyncio.run(steps())

    assert Failing.calls == EXPIRY_ATTEMPTS
    assert platform.disconnections == []


def _request(countdown_id):
    return GetCountdownRequest(countdown_id=countdown_id)
