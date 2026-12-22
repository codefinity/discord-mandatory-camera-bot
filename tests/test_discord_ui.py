"""The /camera commands as Discord sees them, the cards, the timer's face, and a message for every refusal."""

from dataclasses import replace
from datetime import timedelta

import discord
import pytest
from discord import app_commands

from bot.adapters.driving.discord.ui.commands import (
    camera_group,
    session_ended_embed,
    session_started_embed,
    status_embed,
)
from bot.adapters.driving.discord.ui.messages import explain, listed
from bot.adapters.driving.discord.ui.timer import (
    outcome_embed,
    seconds_left,
    timer_bar,
    timer_content,
    timer_embed,
)
from bot.core.domain import errors
from bot.core.domain.errors import BotLacksPermissions, DomainError
from bot.core.domain.session import CountdownStatus
from bot.core.ports.driving.queries.camera import CountdownCard
from bot.core.ports.driving.queries.session import BannedMember, SessionCard, SessionStatus
from tests.fakes import START

USER_ID = 987654321098765432
SESSION = SessionCard(
    session_id=1,
    guild_id=1,
    channel_id=1234567890123456789,
    moderator_id=111111111111111111,
    started_by=222222222222222222,
    started_at=START,
    ended_at=None,
    ended_by=None,
)
COUNTDOWN = CountdownCard(
    countdown_id=7,
    session_id=1,
    guild_id=1,
    channel_id=SESSION.channel_id,
    user_id=USER_ID,
    started_at=START,
    deadline=START + timedelta(seconds=30),
    status=CountdownStatus.RUNNING,
)


def at(seconds_in: float):
    return START + timedelta(seconds=seconds_in)


# --- The commands -------------------------------------------------------------------


def test_camera_is_one_command_with_the_subcommands_for_sessions_and_moderation():
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))
    payload = camera_group.to_dict(tree)

    assert (payload["name"], camera_group.guild_only) == ("camera", True)
    options = {option["name"]: [o["name"] for o in option.get("options", [])] for option in payload["options"]}
    assert options == {
        "start": [],
        "stop": [],
        "status": [],
        "kick": ["member"],
        "ban": ["member"],
        "unban": ["member"],
        "transfer": ["member"],
    }
    for option in payload["options"]:
        for member in option.get("options", []):
            assert (member["type"], member["required"]) == (discord.AppCommandOptionType.user.value, True)


# --- Every refusal has its own message ----------------------------------------------


def domain_errors():
    for name in dir(errors):
        value = getattr(errors, name)
        if isinstance(value, type) and issubclass(value, DomainError) and value is not DomainError:
            yield value(("Move Members",)) if value is BotLacksPermissions else value()


@pytest.mark.parametrize("error", list(domain_errors()), ids=lambda e: type(e).__name__)
def test_every_refusal_is_explained(error):
    assert explain(error) != explain(DomainError())


def test_the_missing_permissions_are_named():
    assert "**Embed Links** and **Move Members**" in explain(BotLacksPermissions(("Embed Links", "Move Members")))
    assert listed(("View Channels", "Send Messages", "Move Members")) == (
        "**View Channels**, **Send Messages** and **Move Members**"
    )


# --- The timer card -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds_in", "bar", "left"),
    [
        (0, "\N{LARGE GREEN SQUARE}" * 10, 30),
        (10, "\N{LARGE GREEN SQUARE}" * 7 + "\N{BLACK LARGE SQUARE}" * 3, 20),
        (20, "\N{LARGE YELLOW SQUARE}" * 4 + "\N{BLACK LARGE SQUARE}" * 6, 10),
        (25.5, "\N{LARGE RED SQUARE}" * 2 + "\N{BLACK LARGE SQUARE}" * 8, 5),
        (30, "\N{BLACK LARGE SQUARE}" * 10, 0),
        (45, "\N{BLACK LARGE SQUARE}" * 10, 0),
    ],
)
def test_the_bar_empties_as_the_time_runs_out(seconds_in, bar, left):
    assert timer_bar(COUNTDOWN, at(seconds_in)) == bar
    assert seconds_left(COUNTDOWN, at(seconds_in)) == left


def test_the_timer_card_mentions_the_member_and_counts_down_live():
    embed = timer_embed(COUNTDOWN, at(10))

    assert timer_content(COUNTDOWN) == f"<@{USER_ID}>, turn your camera on within 30 seconds."
    assert "Turn your camera on" in embed.title
    assert f"<@{USER_ID}>" in embed.description
    assert discord.utils.format_dt(COUNTDOWN.deadline, "R") in embed.description  # Discord counts this down
    assert "**20 s**" in embed.description
    assert embed.colour == discord.Colour.green()
    assert timer_embed(COUNTDOWN, at(28)).colour == discord.Colour.red()


@pytest.mark.parametrize(
    ("status", "title", "colour"),
    [
        (CountdownStatus.CAMERA_ON, "Camera on", discord.Colour.green()),
        (CountdownStatus.DISCONNECTED, "Time's up", discord.Colour.red()),
        (CountdownStatus.FAILED, "Time's up", discord.Colour.orange()),
        (CountdownStatus.LEFT, "No longer in the channel", discord.Colour.light_grey()),
        (CountdownStatus.ENDED, "Session ended", discord.Colour.light_grey()),
    ],
)
def test_the_card_shows_how_the_countdown_ended(status, title, colour):
    embed = outcome_embed(replace(COUNTDOWN, status=status))

    assert title in embed.title
    assert embed.colour == colour
    assert f"<@{USER_ID}>" in embed.description


def test_a_failed_countdown_says_what_the_bot_needs():
    assert "**Move Members**" in outcome_embed(replace(COUNTDOWN, status=CountdownStatus.FAILED)).description


# --- The session cards --------------------------------------------------------------


def test_the_session_card_names_the_channel_the_rule_and_the_moderator():
    embed = session_started_embed(SESSION)

    assert f"<#{SESSION.channel_id}>" in embed.description
    assert "**30 seconds**" in embed.description
    assert [(field.name, field.value) for field in embed.fields] == [
        ("Moderator", f"<@{SESSION.moderator_id}>"),
        ("Started", discord.utils.format_dt(START, "R")),
    ]


def test_the_ended_card_says_who_ended_it():
    ended = session_ended_embed(replace(SESSION, ended_at=at(60), ended_by=SESSION.moderator_id))
    by_the_bot = session_ended_embed(replace(SESSION, ended_at=at(60)))

    assert [(f.name, f.value) for f in ended.fields] == [("Ended by", f"<@{SESSION.moderator_id}>")]
    assert by_the_bot.fields == []


def test_status_lists_the_cameras_off_the_bans_and_the_tallies():
    status = SessionStatus(
        session=SESSION,
        countdowns=(COUNTDOWN,),
        banned=(BannedMember(user_id=333, banned_by=SESSION.moderator_id, banned_at=START),),
        kicks=1,
        disconnects=2,
    )

    fields = {field.name: field.value for field in status_embed(status).fields}

    assert fields["Moderator"] == f"<@{SESSION.moderator_id}>"
    assert fields["Camera off"] == f"<@{USER_ID}>: disconnecting {discord.utils.format_dt(COUNTDOWN.deadline, 'R')}"
    assert fields["Banned"] == f"<@333>, by <@{SESSION.moderator_id}>"
    assert fields["So far"] == "2 members disconnected for their camera · 1 kick"


def test_status_with_everyone_on_camera_and_long_lists():
    quiet = {f.name: f.value for f in status_embed(SessionStatus(SESSION, (), (), 0, 0)).fields}
    many = tuple(replace(COUNTDOWN, countdown_id=i, user_id=i) for i in range(1, 21))
    crowded = {f.name: f.value for f in status_embed(SessionStatus(SESSION, many, (), 0, 0)).fields}

    assert (quiet["Camera off"], quiet["Banned"]) == ("Everyone here has their camera on.", "No one.")
    assert crowded["Camera off"].endswith("and 5 more")
    assert len(crowded["Camera off"]) <= 1024
