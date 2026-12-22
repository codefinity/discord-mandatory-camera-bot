"""The moderator kicks, bans and unbans members (no Discord, no database)."""

import asyncio

import pytest

from bot.core.domain.errors import (
    AlreadyBanned,
    BotLacksPermissions,
    CannotTargetYourself,
    MissingRole,
    NoSession,
    NotBanned,
    NotInChannel,
    NotTheModerator,
)
from bot.core.domain.session import CountdownStatus, ModerationAction
from bot.core.ports.driven.chat_platform import DisconnectReason
from bot.core.ports.driving.commands.camera import TrackVoiceStateRequest
from bot.core.ports.driving.commands.moderation import BanMemberRequest, KickMemberRequest, UnbanMemberRequest
from bot.core.ports.driving.commands.session import EndSessionRequest, StartSessionRequest
from tests.fakes import (
    CHANNEL_ID,
    COHOST_ID,
    GUILD_ID,
    HOST_ID,
    MEMBER_ID,
    OTHER_CHANNEL_ID,
    OTHER_MEMBER_ID,
)


def start(use_cases, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    return asyncio.run(use_cases.start_session.execute(StartSessionRequest(actor_id=actor_id, channel_id=channel_id)))


def kick(use_cases, target_id, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    asyncio.run(
        use_cases.kick_member.execute(KickMemberRequest(actor_id=actor_id, channel_id=channel_id, target_id=target_id))
    )


def ban(use_cases, target_id, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    asyncio.run(
        use_cases.ban_member.execute(BanMemberRequest(actor_id=actor_id, channel_id=channel_id, target_id=target_id))
    )


def unban(use_cases, target_id, *, actor_id=HOST_ID, channel_id=CHANNEL_ID):
    asyncio.run(
        use_cases.unban_member.execute(UnbanMemberRequest(actor_id=actor_id, channel_id=channel_id, target_id=target_id))
    )


def joins(use_cases, platform, user_id, channel_id=CHANNEL_ID, *, camera_on=False):
    """The member joins the channel in Discord, and the bot hears about it."""
    platform.join(user_id, channel_id, camera_on=camera_on)
    return asyncio.run(
        use_cases.track_voice_state.execute(
            TrackVoiceStateRequest(
                guild_id=GUILD_ID,
                user_id=user_id,
                is_bot=False,
                channel_id=channel_id,
                previous_channel_id=None,
                camera_on=camera_on,
            )
        )
    )


# --- /camera kick -----------------------------------------------------------------


def test_the_moderator_kicks_a_member_out_of_the_channel(use_cases, platform, store):
    platform.join(MEMBER_ID)
    session_id = start(use_cases)

    kick(use_cases, MEMBER_ID)

    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.KICKED)]
    assert [c.status for c in store.countdowns_of(MEMBER_ID)] == [CountdownStatus.LEFT]
    assert store.actions == [(session_id, ModerationAction.KICK, HOST_ID, MEMBER_ID)]


def test_a_kicked_member_may_join_again_and_gets_30_seconds_again(use_cases, platform, store):
    platform.join(MEMBER_ID)
    start(use_cases)
    kick(use_cases, MEMBER_ID)

    assert joins(use_cases, platform, MEMBER_ID) is not None
    assert [c.status for c in store.countdowns_of(MEMBER_ID)] == [CountdownStatus.LEFT, CountdownStatus.RUNNING]


@pytest.mark.parametrize(
    ("actor_id", "target_id", "error"),
    [
        (HOST_ID, HOST_ID, CannotTargetYourself),
        (HOST_ID, OTHER_MEMBER_ID, NotInChannel),
        (COHOST_ID, MEMBER_ID, NotTheModerator),
        (MEMBER_ID, OTHER_MEMBER_ID, MissingRole),
    ],
)
def test_kick_is_refused(use_cases, platform, store, actor_id, target_id, error):
    platform.join(HOST_ID, camera_on=True)
    platform.join(MEMBER_ID, camera_on=True)
    start(use_cases)

    with pytest.raises(error):
        kick(use_cases, target_id, actor_id=actor_id)

    assert platform.disconnections == []
    assert store.actions == []


def test_a_member_in_another_channel_is_not_kicked(use_cases, platform):
    platform.join(MEMBER_ID, OTHER_CHANNEL_ID)
    start(use_cases)

    with pytest.raises(NotInChannel):
        kick(use_cases, MEMBER_ID)
    assert platform.connected(OTHER_CHANNEL_ID) == {MEMBER_ID: False}


def test_kick_says_so_when_discord_refuses(use_cases, platform, store):
    platform.join(MEMBER_ID)
    start(use_cases)
    platform.forbidden.add(CHANNEL_ID)  # Someone took Move Members away from the bot.

    with pytest.raises(BotLacksPermissions) as refusal:
        kick(use_cases, MEMBER_ID)

    assert refusal.value.missing == ("Move Members",)
    assert set(store.running()) == {MEMBER_ID}
    assert store.actions == []


def test_kick_without_a_session(use_cases, platform):
    platform.join(MEMBER_ID)

    with pytest.raises(NoSession):
        kick(use_cases, MEMBER_ID)


# --- /camera ban and /camera unban ------------------------------------------------


def test_the_moderator_bans_a_member_who_is_then_disconnected_whenever_they_join(use_cases, platform, store):
    platform.join(MEMBER_ID)
    session_id = start(use_cases)

    ban(use_cases, MEMBER_ID)

    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.BANNED)]
    assert [c.status for c in store.countdowns_of(MEMBER_ID)] == [CountdownStatus.LEFT]
    assert store.actions == [(session_id, ModerationAction.BAN, HOST_ID, MEMBER_ID)]

    assert joins(use_cases, platform, MEMBER_ID, camera_on=True) is None
    assert platform.connected() == {}
    assert platform.disconnections[-1] == (CHANNEL_ID, MEMBER_ID, DisconnectReason.BANNED)
    assert len(store.countdowns_of(MEMBER_ID)) == 1  # no new countdown


def test_a_member_can_be_banned_before_they_join(use_cases, platform):
    start(use_cases)

    ban(use_cases, MEMBER_ID)
    assert platform.disconnections == []

    joins(use_cases, platform, MEMBER_ID)
    assert platform.disconnections == [(CHANNEL_ID, MEMBER_ID, DisconnectReason.BANNED)]


def test_a_ban_holds_when_discord_refuses_to_disconnect(use_cases, platform, store):
    platform.join(MEMBER_ID)
    start(use_cases)
    platform.forbidden.add(CHANNEL_ID)

    with pytest.raises(BotLacksPermissions):
        ban(use_cases, MEMBER_ID)

    assert asyncio.run(store.bans.is_banned(session_id=1, user_id=MEMBER_ID))


def test_unban_lets_the_member_join_again(use_cases, platform, store):
    start(use_cases)
    ban(use_cases, MEMBER_ID)

    unban(use_cases, MEMBER_ID)

    assert joins(use_cases, platform, MEMBER_ID) is not None  # an ordinary countdown
    assert platform.disconnections == []
    assert [action for _, action, _, _ in store.actions] == [ModerationAction.BAN, ModerationAction.UNBAN]


def test_bans_last_only_as_long_as_their_session(use_cases, platform):
    platform.join(HOST_ID, camera_on=True)
    start(use_cases)
    ban(use_cases, MEMBER_ID)
    asyncio.run(use_cases.end_session.execute(EndSessionRequest(actor_id=HOST_ID, channel_id=CHANNEL_ID)))
    start(use_cases)

    assert joins(use_cases, platform, MEMBER_ID) is not None
    assert platform.disconnections == []


@pytest.mark.parametrize(
    ("actor_id", "target_id", "error"),
    [
        (HOST_ID, HOST_ID, CannotTargetYourself),
        (COHOST_ID, MEMBER_ID, NotTheModerator),
        (MEMBER_ID, OTHER_MEMBER_ID, MissingRole),
    ],
)
def test_ban_is_refused(use_cases, store, actor_id, target_id, error):
    start(use_cases)

    with pytest.raises(error):
        ban(use_cases, target_id, actor_id=actor_id)
    assert store.ban_records == []


def test_ban_twice_and_unban_twice(use_cases):
    start(use_cases)
    ban(use_cases, MEMBER_ID)
    with pytest.raises(AlreadyBanned):
        ban(use_cases, MEMBER_ID)

    unban(use_cases, MEMBER_ID)
    with pytest.raises(NotBanned):
        unban(use_cases, MEMBER_ID)
    with pytest.raises(CannotTargetYourself):
        unban(use_cases, HOST_ID)


def test_only_the_moderator_unbans(use_cases):
    start(use_cases)
    ban(use_cases, MEMBER_ID)

    with pytest.raises(NotTheModerator):
        unban(use_cases, MEMBER_ID, actor_id=COHOST_ID)
