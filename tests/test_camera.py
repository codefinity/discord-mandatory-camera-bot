"""Enforcing cameras: voice updates, countdowns running out, and catching up after a restart (no Discord, no database)."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.session import CountdownStatus
from bot.core.ports.driven.chat_platform import DisconnectReason
from bot.core.ports.driving.commands.camera import ExpireCountdownRequest, TrackVoiceStateRequest
from bot.core.ports.driving.commands.moderation import BanMemberRequest
from bot.core.ports.driving.commands.session import StartSessionRequest
from bot.core.ports.driving.queries.camera import (
    CountdownCard,
    GetCountdownRequest,
    ListRunningCountdownsRequest,
)
from bot.core.ports.driving.queries.session import GetSessionRequest
from tests.fakes import (
    CHANNEL_ID,
    COHOST_ID,
    GRACE,
    GUILD_ID,
    HOST_ID,
    MEMBER_ID,
    MUSIC_BOT_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    START,
)


def start(use_cases, *, channel_id=CHANNEL_ID, actor_id=HOST_ID):
    return asyncio.run(use_cases.start_session.execute(StartSessionRequest(actor_id=actor_id, channel_id=channel_id)))


def update(use_cases, user_id, *, channel_id, previous_channel_id=None, camera_on=False, is_bot=False):
    """The bot hears of a voice update."""
    return asyncio.run(
        use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(
                guild_id=GUILD_ID,
                user_id=user_id,
                is_bot=is_bot,
                channel_id=channel_id,
                previous_channel_id=previous_channel_id,
                camera_on=camera_on,
            )
        )
    )


def joins(use_cases, platform, user_id, channel_id=CHANNEL_ID, *, camera_on=False, is_bot=False):
    previous = next((c for c, members in platform.voice.items() if user_id in members), None)
    platform.join(user_id, channel_id, camera_on=camera_on)
    return update(
        use_cases, user_id, channel_id=channel_id, previous_channel_id=previous, camera_on=camera_on, is_bot=is_bot
    )


def leaves(use_cases, platform, user_id, *, is_bot=False):
    previous = next(c for c, members in platform.voice.items() if user_id in members)
    platform.leave(user_id)
    return update(use_cases, user_id, channel_id=None, previous_channel_id=previous, is_bot=is_bot)


def turns_camera(use_cases, platform, user_id, on):
    channel_id = next(c for c, members in platform.voice.items() if user_id in members)
    platform.camera(user_id, on)
    return update(use_cases, user_id, channel_id=channel_id, previous_channel_id=channel_id, camera_on=on)


def expire(use_cases, countdown_id):
    asyncio.run(use_cases.expire_countdown.execute(ExpireCountdownRequest(countdown_id=countdown_id)))


def countdown(use_cases, countdown_id):
    return asyncio.run(use_cases.get_countdown.execute(GetCountdownRequest(countdown_id=countdown_id)))


def sync(use_cases):
    asyncio.run(use_cases.sync_sessions.execute())


@pytest.fixture
def session_id(use_cases, platform):
    """A session in CHANNEL_ID, whose moderator is in the call with their camera on."""
    platform.join(HOST_ID, camera_on=True)
    return start(use_cases)


# --- Joining, the camera, leaving -------------------------------------------------


def test_a_member_who_joins_with_their_camera_off_has_30_seconds(use_cases, platform, session_id, clock):
    clock.advance(5)

    countdown_id = joins(use_cases, platform, MEMBER_ID)

    assert countdown(use_cases, countdown_id) == CountdownCard(
        countdown_id=countdown_id,
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        user_id=MEMBER_ID,
        started_at=START + timedelta(seconds=5),
        deadline=START + timedelta(seconds=35),
        status=CountdownStatus.RUNNING,
    )


def test_a_member_who_joins_with_their_camera_on_has_nothing_to_do(use_cases, platform, store, session_id):
    assert joins(use_cases, platform, MEMBER_ID, camera_on=True) is None
    assert store.countdown_records == []


def test_turning_the_camera_on_stops_the_countdown_and_off_starts_a_new_one(use_cases, platform, store, session_id, clock):
    first = joins(use_cases, platform, MEMBER_ID)
    clock.advance(20)

    assert turns_camera(use_cases, platform, MEMBER_ID, True) is None
    assert countdown(use_cases, first).status is CountdownStatus.CAMERA_ON

    clock.advance(60)
    second = turns_camera(use_cases, platform, MEMBER_ID, False)
    assert countdown(use_cases, second).deadline == clock() + GRACE  # 30 seconds again, from now


def test_a_running_countdown_is_not_restarted(use_cases, platform, session_id, clock):
    first = joins(use_cases, platform, MEMBER_ID)
    clock.advance(20)

    # The same state again, such as a mute: no new countdown, the deadline holds.
    assert update(use_cases, MEMBER_ID, channel_id=CHANNEL_ID, previous_channel_id=CHANNEL_ID) is None
    assert countdown(use_cases, first).deadline == START + GRACE


def test_leaving_stops_the_countdown(use_cases, platform, session_id):
    countdown_id = joins(use_cases, platform, MEMBER_ID)

    leaves(use_cases, platform, MEMBER_ID)

    assert countdown(use_cases, countdown_id).status is CountdownStatus.LEFT


def test_moving_from_one_session_to_another(use_cases, platform, store, session_id):
    platform.join(COHOST_ID, OTHER_CHANNEL_ID, camera_on=True)
    other_session_id = start(use_cases, channel_id=OTHER_CHANNEL_ID, actor_id=COHOST_ID)
    first = joins(use_cases, platform, MEMBER_ID)

    second = joins(use_cases, platform, MEMBER_ID, OTHER_CHANNEL_ID)

    assert countdown(use_cases, first).status is CountdownStatus.LEFT
    assert countdown(use_cases, second).session_id == other_session_id


def test_nothing_happens_in_channels_without_a_session(use_cases, platform, store, session_id):
    assert joins(use_cases, platform, MEMBER_ID, OTHER_CHANNEL_ID) is None
    assert leaves(use_cases, platform, MEMBER_ID) is None
    assert store.countdown_records == []


def test_bots_need_no_camera(use_cases, platform, store, session_id):
    assert joins(use_cases, platform, MUSIC_BOT_ID, is_bot=True) is None
    assert store.countdown_records == []


def test_the_session_ends_when_everyone_has_left(use_cases, platform, store, session_id):
    countdown_id = joins(use_cases, platform, MEMBER_ID)
    joins(use_cases, platform, MUSIC_BOT_ID, is_bot=True)
    leaves(use_cases, platform, HOST_ID)
    assert store.session(session_id).ended_at is None  # MEMBER is still there

    leaves(use_cases, platform, MEMBER_ID)  # only a bot is left

    card = asyncio.run(use_cases.get_session.execute(GetSessionRequest(session_id=session_id)))
    assert card.ended_at is not None and card.ended_by is None
    assert countdown(use_cases, countdown_id).status is CountdownStatus.LEFT
    assert joins(use_cases, platform, OTHER_MEMBER_ID) is None  # cameras are optional again


# --- The deadline -----------------------------------------------------------------


def test_at_the_deadline_a_member_whose_camera_is_off_is_disconnected(use_cases, platform, session_id, clock):
    countdown_id = joins(use_cases, platform, MEMBER_ID)

    clock.advance(29.9)
    expire(use_cases, countdown_id)  # too early: nothing happens
    assert countdown(use_cases, countdown_id).status is CountdownStatus.RUNNING
    assert platform.disconnections == []

    clock.advance(0.1)
    expire(use_cases, countdown_id)
    assert countdown(use_cases, countdown_id).status is CountdownStatus.DISCONNECTED
    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.CAMERA_OFF)]

    expire(use_cases, countdown_id)  # closed: nothing more happens
    assert len(platform.disconnections) == 1


def test_discord_decides_at_the_deadline_not_what_the_bot_last_heard(use_cases, platform, session_id, clock):
    turned_on = joins(use_cases, platform, MEMBER_ID)
    left = joins(use_cases, platform, OTHER_MEMBER_ID)
    platform.camera(MEMBER_ID, True)  # updates the bot missed
    platform.leave(OTHER_MEMBER_ID)
    clock.advance(30)

    expire(use_cases, turned_on)
    expire(use_cases, left)

    assert countdown(use_cases, turned_on).status is CountdownStatus.CAMERA_ON
    assert countdown(use_cases, left).status is CountdownStatus.LEFT
    assert platform.disconnections == []


def test_when_discord_refuses_the_countdown_fails(use_cases, platform, session_id, clock):
    countdown_id = joins(use_cases, platform, MEMBER_ID)
    platform.forbidden.add(CHANNEL_ID)
    clock.advance(30)

    expire(use_cases, countdown_id)

    assert countdown(use_cases, countdown_id).status is CountdownStatus.FAILED
    assert platform.connected() == {HOST_ID: True, MEMBER_ID: False}


def test_a_countdown_of_an_ended_session_ends(use_cases, platform, store, session_id, clock):
    countdown_id = joins(use_cases, platform, MEMBER_ID)
    asyncio.run(store.sessions.end(session_id, ended_by=HOST_ID))  # but not its countdowns, as in a race
    clock.advance(30)

    expire(use_cases, countdown_id)

    assert countdown(use_cases, countdown_id).status is CountdownStatus.ENDED
    assert platform.disconnections == []


def test_expire_ignores_an_unknown_countdown(use_cases):
    expire(use_cases, 404)


# --- After a restart --------------------------------------------------------------


def test_sync_catches_up_with_what_changed_while_the_bot_was_away(use_cases, platform, store, session_id, clock):
    turned_on = joins(use_cases, platform, MEMBER_ID)
    left = joins(use_cases, platform, OTHER_MEMBER_ID)
    still_off = joins(use_cases, platform, MUSIC_BOT_ID, is_bot=True)  # None: a bot
    # While the bot is away:
    platform.camera(MEMBER_ID, True)
    platform.leave(OTHER_MEMBER_ID)
    platform.join(COHOST_ID)  # joined with the camera off
    platform.camera(HOST_ID, False)  # turned it off
    clock.advance(10)

    sync(use_cases)

    assert still_off is None
    assert countdown(use_cases, turned_on).status is CountdownStatus.CAMERA_ON
    assert countdown(use_cases, left).status is CountdownStatus.LEFT
    running = store.running()
    assert set(running) == {COHOST_ID, HOST_ID}
    assert {r.deadline for r in running.values()} == {clock() + GRACE}


def test_sync_keeps_the_deadline_of_a_countdown_that_kept_running(use_cases, platform, store, session_id, clock):
    countdown_id = joins(use_cases, platform, MEMBER_ID)
    clock.advance(60)  # the deadline passed while the bot was away

    sync(use_cases)

    assert list(store.running()) == [MEMBER_ID]
    assert countdown(use_cases, countdown_id).deadline == START + GRACE  # its timer expires it at once


def test_sync_ends_sessions_whose_channel_is_empty_or_gone(use_cases, platform, store, session_id):
    platform.join(COHOST_ID, OTHER_CHANNEL_ID)
    other_session_id = start(use_cases, channel_id=OTHER_CHANNEL_ID, actor_id=COHOST_ID)
    platform.leave(HOST_ID)
    platform.join(MUSIC_BOT_ID)  # only a bot in CHANNEL
    del platform.channels[OTHER_CHANNEL_ID]  # deleted

    sync(use_cases)

    assert store.session(session_id).ended_at is not None
    assert store.session(other_session_id).ended_at is not None
    assert store.running() == {}


def test_sync_disconnects_banned_members(use_cases, platform, store, session_id):
    asyncio.run(use_cases.ban_member.execute(BanMemberRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID, target_id=MEMBER_ID)))
    platform.join(MEMBER_ID)  # rejoined while the bot was away

    sync(use_cases)

    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.BANNED)]
    assert store.running() == {}


def test_running_countdowns_soonest_first(use_cases, platform, session_id, clock):
    platform.join(COHOST_ID, OTHER_CHANNEL_ID, camera_on=True)
    other_session_id = start(use_cases, channel_id=OTHER_CHANNEL_ID, actor_id=COHOST_ID)
    first = joins(use_cases, platform, MEMBER_ID)
    clock.advance(1)
    second = joins(use_cases, platform, OTHER_MEMBER_ID, OTHER_CHANNEL_ID)

    every = asyncio.run(use_cases.list_running_countdowns.execute(ListRunningCountdownsRequest()))
    others = asyncio.run(
        use_cases.list_running_countdowns.execute(ListRunningCountdownsRequest(session_id=other_session_id))
    )

    assert [c.countdown_id for c in every] == [first, second]
    assert [c.countdown_id for c in others] == [second]
