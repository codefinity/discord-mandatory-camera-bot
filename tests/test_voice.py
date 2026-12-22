"""Discord's voice updates and reconnections, as the client hands them to the core (no Discord)."""

import asyncio
from types import SimpleNamespace

import pytest

from bot.adapters.driving.discord.voice import resume_sessions, track_voice_state, voice_request
from bot.core.domain.session import CountdownStatus
from bot.core.ports.driving.commands.camera import TrackVoiceStateRequest
from bot.core.ports.driving.commands.session import StartSessionRequest
from tests.discord_fakes import FakeClient
from tests.fakes import CHANNEL_ID, GUILD_ID, HOST_ID, MEMBER_ID, OTHER_CHANNEL_ID, OTHER_MEMBER_ID

MEMBER = SimpleNamespace(id=MEMBER_ID, bot=False, guild=SimpleNamespace(id=GUILD_ID))


def state(channel_id=None, *, camera_on=False, muted=False, streaming=False):
    channel = SimpleNamespace(id=channel_id) if channel_id is not None else None
    return SimpleNamespace(channel=channel, self_video=camera_on, self_mute=muted, self_stream=streaming)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (state(CHANNEL_ID), state(CHANNEL_ID, muted=True)),
        (state(CHANNEL_ID), state(CHANNEL_ID, streaming=True)),  # screen sharing isn't a camera
        (state(CHANNEL_ID, camera_on=True), state(CHANNEL_ID, camera_on=True, muted=True)),
    ],
)
def test_changes_that_are_not_about_the_channel_or_camera_are_ignored(before, after):
    assert voice_request(MEMBER, before, after) is None


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (state(), state(CHANNEL_ID), (CHANNEL_ID, None, False)),  # joined
        (state(CHANNEL_ID), state(), (None, CHANNEL_ID, False)),  # left
        (state(CHANNEL_ID), state(OTHER_CHANNEL_ID, camera_on=True), (OTHER_CHANNEL_ID, CHANNEL_ID, True)),  # moved
        (state(CHANNEL_ID), state(CHANNEL_ID, camera_on=True), (CHANNEL_ID, CHANNEL_ID, True)),  # camera on
        (state(CHANNEL_ID, camera_on=True), state(CHANNEL_ID), (CHANNEL_ID, CHANNEL_ID, False)),  # camera off
    ],
)
def test_joining_leaving_moving_and_the_camera_go_to_the_core(before, after, expected):
    assert voice_request(MEMBER, before, after) == TrackVoiceStateRequest(
        guild_id=GUILD_ID,
        user_id=MEMBER_ID,
        is_bot=False,
        channel_id=expected[0],
        previous_channel_id=expected[1],
        camera_on=expected[2],
    )


def test_a_member_who_joins_a_session_with_their_camera_off_gets_a_timer(use_cases, platform, store):
    client = FakeClient(use_cases)

    async def steps():
        await use_cases.start_session.execute(StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID))
        platform.join(MEMBER_ID)
        await track_voice_state(client, MEMBER, state(), state(CHANNEL_ID))
        await track_voice_state(client, MEMBER, state(CHANNEL_ID), state(CHANNEL_ID, muted=True))

    asyncio.run(steps())

    assert client.timers.tracked == [store.running()[MEMBER_ID].countdown_id]
    assert client.timers.refreshes == 1  # the mute changed nothing


def test_turning_the_camera_on_wakes_the_timers(use_cases, platform, store):
    client = FakeClient(use_cases)

    async def steps():
        platform.join(MEMBER_ID)
        await use_cases.start_session.execute(StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID))
        platform.camera(MEMBER_ID, True)
        await track_voice_state(client, MEMBER, state(CHANNEL_ID), state(CHANNEL_ID, camera_on=True))

    asyncio.run(steps())

    assert client.timers.tracked == []
    assert client.timers.refreshes == 1
    assert [c.status for c in store.countdowns_of(MEMBER_ID)] == [CountdownStatus.CAMERA_ON]


def test_after_a_reconnection_every_running_countdown_gets_its_timer(use_cases, platform, store):
    client = FakeClient(use_cases)

    async def steps():
        platform.join(MEMBER_ID)
        await use_cases.start_session.execute(StartSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID))
        platform.join(OTHER_MEMBER_ID)  # while the bot was away
        await resume_sessions(client)

    asyncio.run(steps())

    running = store.running()
    assert set(running) == {MEMBER_ID, OTHER_MEMBER_ID}
    assert sorted(client.timers.tracked) == sorted(c.countdown_id for c in running.values())
