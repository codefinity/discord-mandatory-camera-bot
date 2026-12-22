"""The /camera commands' flows: who sees which answer, and which timers start (no Discord)."""

import asyncio
from types import SimpleNamespace

import pytest

from bot.adapters.driving.discord.ui.commands import (
    ban_command,
    banned_message,
    kick_command,
    kicked_message,
    start_command,
    status_command,
    stop_command,
    transfer_command,
    unban_command,
    unbanned_message,
)
from bot.adapters.driving.discord.ui.messages import explain
from bot.core.domain.errors import (
    MissingRole,
    NoSession,
    NotAVoiceChannel,
    NotInChannel,
    NotTheModerator,
    SessionAlreadyRunning,
)
from tests.discord_fakes import FakeClient, FakeInteraction
from tests.fakes import (
    CHANNEL_ID,
    COHOST_ID,
    HOST_ID,
    MEMBER_ID,
    OTHER_MEMBER_ID,
    TEXT_CHANNEL_ID,
)


@pytest.fixture
def client(use_cases):
    return FakeClient(use_cases)


def use(client, command, user_id=HOST_ID, channel_id=CHANNEL_ID, member_id=None):
    """A member uses the command in a channel's chat, naming a member if the command takes one."""
    interaction = FakeInteraction(client, user_id, channel_id=channel_id)
    arguments = () if member_id is None else (SimpleNamespace(id=member_id),)
    asyncio.run(command.callback(interaction, *arguments))
    return interaction


def only_answer(interaction):
    [(content, options)] = interaction.answers
    return content, options


def is_private(options):
    return options.get("ephemeral", False)


# --- /camera start ----------------------------------------------------------------


def test_start_posts_the_session_card_for_everyone_and_starts_the_timers(client, platform, store):
    platform.join(HOST_ID, camera_on=True)
    platform.join(MEMBER_ID)
    platform.join(OTHER_MEMBER_ID)

    interaction = use(client, start_command)

    content, options = only_answer(interaction)
    assert not is_private(options)
    assert "Cameras on" in options["embed"].title
    assert options["allowed_mentions"].users is False  # the card's mentions notify no one
    assert sorted(client.timers.tracked) == sorted(c.countdown_id for c in store.running().values())
    assert len(client.timers.tracked) == 2


@pytest.mark.parametrize(
    ("user_id", "channel_id", "error"),
    [(MEMBER_ID, CHANNEL_ID, MissingRole()), (HOST_ID, TEXT_CHANNEL_ID, NotAVoiceChannel())],
)
def test_start_refusals_are_private(client, store, user_id, channel_id, error):
    interaction = use(client, start_command, user_id=user_id, channel_id=channel_id)

    content, options = only_answer(interaction)
    assert (content, is_private(options)) == (explain(error), True)
    assert client.timers.tracked == []


def test_a_second_start_is_refused(client):
    use(client, start_command)

    content, options = only_answer(use(client, start_command, user_id=COHOST_ID))

    assert (content, is_private(options)) == (explain(SessionAlreadyRunning()), True)


# --- /camera stop -----------------------------------------------------------------


def test_stop_posts_the_end_for_everyone_and_wakes_the_timers(client, platform):
    platform.join(MEMBER_ID)
    use(client, start_command)

    interaction = use(client, stop_command)

    content, options = only_answer(interaction)
    assert not is_private(options)
    assert "ended" in options["embed"].title
    assert client.timers.refreshes == 1


def test_stop_by_someone_else_is_refused(client):
    use(client, start_command)

    content, options = only_answer(use(client, stop_command, user_id=COHOST_ID))

    assert (content, is_private(options)) == (explain(NotTheModerator()), True)
    assert client.timers.refreshes == 0


# --- /camera transfer -------------------------------------------------------------


def test_transfer_announces_the_new_moderator_and_notifies_only_them(client, platform):
    platform.join(COHOST_ID, camera_on=True)
    use(client, start_command)

    interaction = use(client, transfer_command, member_id=COHOST_ID)

    content, options = only_answer(interaction)
    assert not is_private(options)
    assert content == f"<@{COHOST_ID}>"
    assert [user.id for user in options["allowed_mentions"].users] == [COHOST_ID]
    assert f"<@{COHOST_ID}>" in options["embed"].description and f"<@{HOST_ID}>" in options["embed"].description


def test_transfer_to_someone_not_in_the_channel_is_refused(client):
    use(client, start_command)

    content, options = only_answer(use(client, transfer_command, member_id=COHOST_ID))

    assert (content, is_private(options)) == (explain(NotInChannel()), True)


# --- /camera kick, ban, unban -----------------------------------------------------


def test_kick_answers_only_the_moderator(client, platform):
    platform.join(MEMBER_ID)
    use(client, start_command)

    interaction = use(client, kick_command, member_id=MEMBER_ID)

    assert interaction.response.deferred == {"ephemeral": True, "thinking": True}
    content, options = only_answer(interaction)
    assert (content, is_private(options)) == (kicked_message(MEMBER_ID), True)
    assert platform.connected() == {}
    assert client.timers.refreshes == 1


def test_a_kick_refusal_is_private_too(client):
    use(client, start_command)

    content, options = only_answer(use(client, kick_command, member_id=MEMBER_ID))

    assert (content, is_private(options)) == (explain(NotInChannel()), True)


def test_ban_and_unban_answer_only_the_moderator(client, platform):
    platform.join(MEMBER_ID)
    use(client, start_command)

    banned = use(client, ban_command, member_id=MEMBER_ID)
    unbanned = use(client, unban_command, member_id=MEMBER_ID)

    assert only_answer(banned)[0] == banned_message(MEMBER_ID)
    assert only_answer(unbanned)[0] == unbanned_message(MEMBER_ID)
    assert is_private(only_answer(banned)[1]) and is_private(only_answer(unbanned)[1])
    assert platform.connected() == {}


# --- /camera status ---------------------------------------------------------------


def test_status_is_private(client, platform):
    platform.join(MEMBER_ID)
    use(client, start_command)

    content, options = only_answer(use(client, status_command, user_id=COHOST_ID))

    assert is_private(options)
    fields = {field.name: field.value for field in options["embed"].fields}
    assert fields["Moderator"] == f"<@{HOST_ID}>"
    assert f"<@{MEMBER_ID}>" in fields["Camera off"]


def test_status_without_a_session(client):
    content, options = only_answer(use(client, status_command))

    assert (content, is_private(options)) == (explain(NoSession()), True)
