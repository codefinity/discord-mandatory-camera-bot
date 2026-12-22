"""The Discord client, without connecting: what it asks Discord for, its commands, and its start-up log."""

import logging
from types import SimpleNamespace

import pytest

from bot.adapters.driving.discord.client import CameraClient, check_roles


def test_the_client_asks_for_servers_members_and_voice_states_only():
    client = CameraClient(allowed_role_ids=frozenset({1}))

    intents = client.intents
    assert (intents.guilds, intents.members, intents.voice_states) == (True, True, True)
    assert (intents.message_content, intents.guild_messages, intents.presences) == (False, False, False)
    assert [command.name for command in client.tree.get_commands()] == ["camera"]


def test_the_client_needs_its_use_cases_before_it_starts():
    client = CameraClient(allowed_role_ids=frozenset({1}))

    with pytest.raises(RuntimeError, match="use_cases"):
        _ = client.use_cases


def test_the_start_up_log_says_who_can_use_the_bot_in_each_server(caplog):
    role = SimpleNamespace(id=700, name="Hosts")
    client = SimpleNamespace(
        allowed_role_ids=frozenset({700, 800}),
        guilds=[
            SimpleNamespace(name="Study Club", roles=[SimpleNamespace(id=1, name="@everyone"), role]),
            SimpleNamespace(name="Other server", roles=[SimpleNamespace(id=2, name="@everyone")]),
        ],
    )

    with caplog.at_level(logging.INFO):
        check_roles(client)

    assert [record.getMessage() for record in caplog.records] == [
        "In 'Study Club', members with 'Hosts' can use /camera",
        "In 'Other server', no one can use /camera: none of ALLOWED_ROLE_IDS is one of its roles",
        "Role 800 in ALLOWED_ROLE_IDS is not a role of any server the bot is in",
    ]
