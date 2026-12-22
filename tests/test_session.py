"""Starting and ending a camera session, handing moderation over, and /camera status (no Discord, no database)."""

import asyncio
from datetime import timedelta

import pytest

from bot.core.domain.errors import (
    BotLacksPermissions,
    CannotTargetYourself,
    CannotViewChannel,
    MissingRole,
    NoSession,
    NotAVoiceChannel,
    NotInChannel,
    NotTheModerator,
    SessionAlreadyRunning,
    TargetIsABot,
    TargetLacksRole,
)
from bot.core.domain.session import CountdownStatus, ModerationAction, NewCountdown
from bot.core.ports.driving.commands.session import (
    EndSessionRequest,
    StartSessionRequest,
    TransferModerationRequest,
)
from bot.core.ports.driving.queries.session import GetSessionRequest, GetSessionStatusRequest, SessionCard
from tests.fakes import (
    CHANNEL_ID,
    COHOST_ID,
    ELSEWHERE_CHANNEL_ID,
    ELSEWHERE_HOST_ID,
    GRACE,
    GUILD_ID,
    HIDDEN_CHANNEL_ID,
    HOST_ID,
    MEMBER_ID,
    MUSIC_BOT_ID,
    NO_PERMISSIONS_CHANNEL_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
    START,
    STRANGER_ID,
    TEXT_CHANNEL_ID,
)


def start(use_cases, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    return asyncio.run(use_cases.start_session.execute(StartSessionRequest(actor_id=actor_id, channel_id=channel_id)))


def stop(use_cases, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    return asyncio.run(use_cases.end_session.execute(EndSessionRequest(actor_id=actor_id, channel_id=channel_id)))


def transfer(use_cases, target_id, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    return asyncio.run(
        use_cases.transfer_moderation.execute(
            TransferModerationRequest(actor_id=actor_id, channel_id=channel_id, target_id=target_id)
        )
    )


def session_card(use_cases, session_id):
    return asyncio.run(use_cases.get_session.execute(GetSessionRequest(session_id=session_id)))


def status(use_cases, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    return asyncio.run(
        use_cases.get_session_status.execute(GetSessionStatusRequest(actor_id=actor_id, channel_id=channel_id))
    )


# --- /camera start ----------------------------------------------------------------


def test_start_makes_the_member_the_moderator_of_a_session_in_the_voice_channel(use_cases):
    session_id = start(use_cases)

    assert session_card(use_cases, session_id) == SessionCard(
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=CHANNEL_ID,
        moderator_id=HOST_ID,
        started_by=HOST_ID,
        started_at=START,
        ended_at=None,
        ended_by=None,
    )


def test_start_gives_everyone_with_their_camera_off_30_seconds_except_bots(use_cases, platform, store):
    platform.join(HOST_ID, camera_on=True)
    platform.join(MEMBER_ID, camera_on=False)
    platform.join(OTHER_MEMBER_ID, camera_on=False)
    platform.join(MUSIC_BOT_ID, camera_on=False)
    platform.join(COHOST_ID, OTHER_CHANNEL_ID, camera_on=False)  # another channel

    session_id = start(use_cases)

    running = store.running()
    assert set(running) == {MEMBER_ID, OTHER_MEMBER_ID}
    for countdown in running.values():
        assert (countdown.session_id, countdown.started_at, countdown.deadline) == (session_id, START, START + GRACE)
    assert GRACE == timedelta(seconds=30)


def test_the_moderator_too_must_turn_their_camera_on(use_cases, platform, store):
    platform.join(HOST_ID, camera_on=False)

    start(use_cases)

    assert set(store.running()) == {HOST_ID}


def test_the_moderator_need_not_be_in_the_call(use_cases, platform, store):
    platform.join(MEMBER_ID)

    start(use_cases)

    assert set(store.running()) == {MEMBER_ID}


@pytest.mark.parametrize(
    ("actor_id", "channel_id", "error"),
    [
        (HOST_ID, TEXT_CHANNEL_ID, NotAVoiceChannel),  # a text channel, or a channel the bot can't see
        (MEMBER_ID, CHANNEL_ID, MissingRole),  # no allowed role
        (OTHER_MEMBER_ID, CHANNEL_ID, MissingRole),  # no role at all
        (STRANGER_ID, CHANNEL_ID, CannotViewChannel),  # not in the server
        (COHOST_ID, HIDDEN_CHANNEL_ID, CannotViewChannel),  # can't see the channel
        (ELSEWHERE_HOST_ID, CHANNEL_ID, MissingRole),  # an allowed role, but of another server
    ],
)
def test_start_is_refused(use_cases, store, actor_id, channel_id, error):
    with pytest.raises(error):
        start(use_cases, actor_id=actor_id, channel_id=channel_id)
    assert store.session_records == []


def test_an_allowed_role_works_in_its_own_server(use_cases):
    session_id = start(use_cases, actor_id=ELSEWHERE_HOST_ID, channel_id=ELSEWHERE_CHANNEL_ID)

    assert session_card(use_cases, session_id).moderator_id == ELSEWHERE_HOST_ID


def test_start_is_refused_where_the_bot_could_not_show_timers_or_disconnect(use_cases, store):
    with pytest.raises(BotLacksPermissions) as refusal:
        start(use_cases, channel_id=NO_PERMISSIONS_CHANNEL_ID)

    assert refusal.value.missing == ("Embed Links", "Move Members")
    assert store.session_records == []


def test_a_voice_channel_has_one_session_at_a_time(use_cases, platform, store):
    platform.join(MEMBER_ID)
    start(use_cases)

    with pytest.raises(SessionAlreadyRunning):
        start(use_cases, actor_id=COHOST_ID)

    assert len(store.session_records) == 1
    assert len(store.countdowns_of(MEMBER_ID)) == 1
    # Other channels are free.
    start(use_cases, actor_id=COHOST_ID, channel_id=OTHER_CHANNEL_ID)


# --- /camera stop -----------------------------------------------------------------


def test_the_moderator_ends_the_session_and_its_countdowns(use_cases, platform, store, clock):
    platform.join(MEMBER_ID)
    session_id = start(use_cases)
    clock.advance(60)

    assert stop(use_cases) == session_id

    card = session_card(use_cases, session_id)
    assert (card.ended_at, card.ended_by) == (START + timedelta(seconds=60), HOST_ID)
    assert [c.status for c in store.countdowns_of(MEMBER_ID)] == [CountdownStatus.ENDED]
    # The channel is free for a new session.
    start(use_cases, actor_id=COHOST_ID)


@pytest.mark.parametrize(
    ("actor_id", "error"),
    [
        (COHOST_ID, NotTheModerator),  # an allowed role, but not the moderator
        (MEMBER_ID, MissingRole),
        (STRANGER_ID, CannotViewChannel),
    ],
)
def test_only_the_moderator_ends_a_session(use_cases, actor_id, error):
    session_id = start(use_cases)

    with pytest.raises(error):
        stop(use_cases, actor_id=actor_id)

    assert session_card(use_cases, session_id).ended_at is None


def test_stop_without_a_session(use_cases):
    with pytest.raises(NoSession):
        stop(use_cases)
    start(use_cases)
    stop(use_cases)
    with pytest.raises(NoSession):
        stop(use_cases)


def test_a_moderator_who_lost_their_role_can_no_longer_moderate(use_cases, platform):
    start(use_cases)
    platform.roles[GUILD_ID][HOST_ID] = set()

    with pytest.raises(MissingRole):
        stop(use_cases)


# --- /camera transfer -------------------------------------------------------------


def test_the_moderator_hands_moderation_to_a_member_in_the_channel(use_cases, platform, store):
    platform.join(COHOST_ID, camera_on=True)
    session_id = start(use_cases)

    assert transfer(use_cases, COHOST_ID) == session_id

    card = session_card(use_cases, session_id)
    assert (card.moderator_id, card.started_by) == (COHOST_ID, HOST_ID)
    assert store.actions == [(session_id, ModerationAction.TRANSFER, HOST_ID, COHOST_ID)]
    # The new moderator moderates; the old one doesn't any more.
    with pytest.raises(NotTheModerator):
        stop(use_cases, actor_id=HOST_ID)
    stop(use_cases, actor_id=COHOST_ID)


@pytest.mark.parametrize(
    ("target_id", "error"),
    [
        (HOST_ID, CannotTargetYourself),
        (OTHER_MEMBER_ID, NotInChannel),  # in the server, but not connected to the channel
        (MUSIC_BOT_ID, TargetIsABot),
        (MEMBER_ID, TargetLacksRole),
    ],
)
def test_transfer_is_refused(use_cases, platform, store, target_id, error):
    platform.join(MEMBER_ID, camera_on=True)
    platform.join(MUSIC_BOT_ID)
    session_id = start(use_cases)

    with pytest.raises(error):
        transfer(use_cases, target_id)

    assert session_card(use_cases, session_id).moderator_id == HOST_ID
    assert store.actions == []


def test_a_member_connected_to_another_channel_is_not_in_the_channel(use_cases, platform):
    platform.join(COHOST_ID, OTHER_CHANNEL_ID)
    start(use_cases)

    with pytest.raises(NotInChannel):
        transfer(use_cases, COHOST_ID)


def test_only_the_moderator_hands_moderation_over(use_cases, platform):
    platform.join(HOST_ID, camera_on=True)
    start(use_cases)

    with pytest.raises(NotTheModerator):
        transfer(use_cases, HOST_ID, actor_id=COHOST_ID)


# --- /camera status ---------------------------------------------------------------


def test_status_shows_the_moderator_the_countdowns_and_the_bans(use_cases, platform, store, clock):
    platform.join(MEMBER_ID)
    session_id = start(use_cases)
    clock.advance(10)
    platform.join(OTHER_MEMBER_ID)
    asyncio.run(store.countdowns.start(_countdown(session_id, OTHER_MEMBER_ID, clock)))
    asyncio.run(store.bans.ban(session_id=session_id, user_id=STRANGER_ID, banned_by=HOST_ID))

    shown = status(use_cases, actor_id=COHOST_ID)  # any member with an allowed role

    assert shown.session.moderator_id == HOST_ID
    assert [c.user_id for c in shown.countdowns] == [MEMBER_ID, OTHER_MEMBER_ID]  # soonest deadline first
    assert [b.user_id for b in shown.banned] == [STRANGER_ID]
    assert (shown.kicks, shown.disconnects) == (0, 0)


@pytest.mark.parametrize(
    ("actor_id", "channel_id", "error"),
    [
        (MEMBER_ID, CHANNEL_ID, MissingRole),
        (HOST_ID, TEXT_CHANNEL_ID, NotAVoiceChannel),
        (HOST_ID, OTHER_CHANNEL_ID, NoSession),
    ],
)
def test_status_is_refused(use_cases, actor_id, channel_id, error):
    start(use_cases)

    with pytest.raises(error):
        status(use_cases, actor_id=actor_id, channel_id=channel_id)


def test_get_session_of_an_unknown_session(use_cases):
    with pytest.raises(NoSession):
        session_card(use_cases, 404)


def _countdown(session_id, user_id, clock):
    return NewCountdown.starting(session_id=session_id, user_id=user_id, now=clock(), grace=GRACE)
