"""Discord UI for /camera: start and stop a session, see its status, and moderate it.

The commands are used in a voice channel's built-in chat (Discord's "text in
voice"), so the channel they are used in is the voice channel itself, and the
session's cards and timers go where the people in the call can see them.

Every check (the member's role, the moderator, the bot's permissions) runs in
the use cases. The cards that concern everyone in the channel (a session
starting or ending, a new moderator) are public; the moderator's confirmations
and /camera status only reach the moderator.
"""

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.messages import channel_of, client_of, mention, refuse
from bot.adapters.driving.discord.ui.timer import CAMERA_EMOJI
from bot.core.domain.errors import DomainError
from bot.core.domain.session import CAMERA_GRACE_PERIOD
from bot.core.ports.driving.commands.moderation import BanMemberRequest, KickMemberRequest, UnbanMemberRequest
from bot.core.ports.driving.commands.session import (
    EndSessionRequest,
    StartSessionRequest,
    TransferModerationRequest,
)
from bot.core.ports.driving.queries.camera import ListRunningCountdownsRequest
from bot.core.ports.driving.queries.session import GetSessionRequest, GetSessionStatusRequest, SessionCard, SessionStatus

GRACE_SECONDS = round(CAMERA_GRACE_PERIOD.total_seconds())
LIST_LIMIT = 15
"""The most members /camera status lists in one field; an embed field holds 1024 characters."""

camera_group = app_commands.Group(
    name="camera", description="Make cameras mandatory in this voice channel.", guild_only=True
)


# --- start, stop, transfer: public ----------------------------------------------


@camera_group.command(name="start", description="Make cameras mandatory in this voice channel. You moderate the session.")
async def start_command(interaction: discord.Interaction) -> None:
    client = client_of(interaction)
    try:
        async with client.state_lock:
            session_id = await client.use_cases.start_session.execute(
                StartSessionRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction))
            )
        card = await client.use_cases.get_session.execute(GetSessionRequest(session_id=session_id))
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.response.send_message(
        embed=session_started_embed(card), allowed_mentions=discord.AllowedMentions.none()
    )
    # Everyone already here with their camera off gets a timer.
    for countdown in await client.use_cases.list_running_countdowns.execute(
        ListRunningCountdownsRequest(session_id=session_id)
    ):
        client.timers.track(countdown.countdown_id)


@camera_group.command(name="stop", description="End this voice channel's camera session (moderator only).")
async def stop_command(interaction: discord.Interaction) -> None:
    client = client_of(interaction)
    try:
        async with client.state_lock:
            session_id = await client.use_cases.end_session.execute(
                EndSessionRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction))
            )
        card = await client.use_cases.get_session.execute(GetSessionRequest(session_id=session_id))
    except DomainError as error:
        await refuse(interaction, error)
        return
    client.timers.refresh()  # The running timers see that the session ended.
    await interaction.response.send_message(
        embed=session_ended_embed(card), allowed_mentions=discord.AllowedMentions.none()
    )


@camera_group.command(
    name="transfer", description="Make another member in this voice channel the session's moderator (moderator only)."
)
@app_commands.describe(member="A member connected to this voice channel, with one of the bot's roles")
async def transfer_command(interaction: discord.Interaction, member: discord.Member) -> None:
    client = client_of(interaction)
    try:
        session_id = await client.use_cases.transfer_moderation.execute(
            TransferModerationRequest(
                actor_id=interaction.user.id, channel_id=channel_of(interaction), target_id=member.id
            )
        )
        card = await client.use_cases.get_session.execute(GetSessionRequest(session_id=session_id))
    except DomainError as error:
        await refuse(interaction, error)
        return
    # Notify the new moderator, and no one else.
    await interaction.response.send_message(
        mention(card.moderator_id),
        embed=moderator_changed_embed(card, previous_id=interaction.user.id),
        allowed_mentions=discord.AllowedMentions(users=[discord.Object(card.moderator_id)], everyone=False, roles=False),
    )


# --- kick, ban, unban: only the moderator sees the answer -----------------------


@camera_group.command(name="kick", description="Disconnect a member from this voice channel (moderator only).")
@app_commands.describe(member="A member connected to this voice channel")
async def kick_command(interaction: discord.Interaction, member: discord.Member) -> None:
    client = client_of(interaction)
    # Disconnecting asks Discord, which may take a moment.
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await client.use_cases.kick_member.execute(
            KickMemberRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction), target_id=member.id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    client.timers.refresh()
    await interaction.followup.send(kicked_message(member.id), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@camera_group.command(
    name="ban", description="Disconnect a member and keep them out of this voice channel until the session ends."
)
@app_commands.describe(member="A member of this server")
async def ban_command(interaction: discord.Interaction, member: discord.Member) -> None:
    client = client_of(interaction)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        await client.use_cases.ban_member.execute(
            BanMemberRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction), target_id=member.id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    client.timers.refresh()
    await interaction.followup.send(banned_message(member.id), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@camera_group.command(name="unban", description="Let a banned member join this voice channel again (moderator only).")
@app_commands.describe(member="A member banned from this session")
async def unban_command(interaction: discord.Interaction, member: discord.Member) -> None:
    client = client_of(interaction)
    try:
        await client.use_cases.unban_member.execute(
            UnbanMemberRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction), target_id=member.id)
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.response.send_message(
        unbanned_message(member.id), ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
    )


# --- status: only the member who asks sees it ------------------------------------


@camera_group.command(name="status", description="Show this voice channel's camera session: its moderator, timers and bans.")
async def status_command(interaction: discord.Interaction) -> None:
    client = client_of(interaction)
    try:
        status = await client.use_cases.get_session_status.execute(
            GetSessionStatusRequest(actor_id=interaction.user.id, channel_id=channel_of(interaction))
        )
    except DomainError as error:
        await refuse(interaction, error)
        return
    await interaction.response.send_message(embed=status_embed(status), ephemeral=True)


# --- Cards and messages -----------------------------------------------------------


def session_started_embed(card: SessionCard) -> discord.Embed:
    embed = discord.Embed(
        title=f"{CAMERA_EMOJI} Cameras on, please",
        description=(
            f"Cameras are now mandatory in <#{card.channel_id}>. Anyone here with their camera off, and anyone "
            f"who joins or turns theirs off, has **{GRACE_SECONDS} seconds** to turn it on, or I disconnect them."
        ),
        colour=discord.Colour.blurple(),
    )
    embed.add_field(name="Moderator", value=mention(card.moderator_id))
    embed.add_field(name="Started", value=discord.utils.format_dt(card.started_at, "R"))
    embed.set_footer(text="The moderator can /camera kick, ban, unban, transfer and stop.")
    return embed


def session_ended_embed(card: SessionCard) -> discord.Embed:
    embed = discord.Embed(
        title=f"{CAMERA_EMOJI} Camera session ended",
        description=f"Cameras are no longer mandatory in <#{card.channel_id}>.",
        colour=discord.Colour.light_grey(),
    )
    if card.ended_by is not None:
        embed.add_field(name="Ended by", value=mention(card.ended_by))
    return embed


def moderator_changed_embed(card: SessionCard, *, previous_id: int) -> discord.Embed:
    embed = discord.Embed(
        title="\N{CLOCKWISE RIGHTWARDS AND LEFTWARDS OPEN CIRCLE ARROWS} New moderator",
        description=(
            f"{mention(card.moderator_id)} now moderates the camera session in <#{card.channel_id}>, "
            f"handed over by {mention(previous_id)}."
        ),
        colour=discord.Colour.blurple(),
    )
    embed.set_footer(text="The moderator can /camera kick, ban, unban, transfer and stop.")
    return embed


def status_embed(status: SessionStatus) -> discord.Embed:
    session = status.session
    embed = discord.Embed(
        title=f"{CAMERA_EMOJI} Camera session",
        description=(
            f"Cameras are mandatory in <#{session.channel_id}> since "
            f"{discord.utils.format_dt(session.started_at, 'R')}."
        ),
        colour=discord.Colour.blurple(),
    )
    embed.add_field(name="Moderator", value=mention(session.moderator_id))
    embed.add_field(name="Started by", value=mention(session.started_by))
    embed.add_field(
        name="Camera off",
        value=_list(
            [
                f"{mention(countdown.user_id)}: disconnecting {discord.utils.format_dt(countdown.deadline, 'R')}"
                for countdown in status.countdowns
            ],
            empty="Everyone here has their camera on.",
        ),
        inline=False,
    )
    embed.add_field(
        name="Banned",
        value=_list(
            [f"{mention(ban.user_id)}, by {mention(ban.banned_by)}" for ban in status.banned], empty="No one."
        ),
        inline=False,
    )
    embed.add_field(
        name="So far",
        value=f"{_count(status.disconnects, 'member')} disconnected for their camera · {_count(status.kicks, 'kick')}",
        inline=False,
    )
    return embed


def kicked_message(user_id: int) -> str:
    return (
        f"Disconnected {mention(user_id)} from this voice channel. They can join again, and then have "
        f"{GRACE_SECONDS} seconds to turn their camera on."
    )


def banned_message(user_id: int) -> str:
    return (
        f"Banned {mention(user_id)} from this camera session. I'll disconnect them whenever they join, "
        "until the session ends or you `/camera unban` them."
    )


def unbanned_message(user_id: int) -> str:
    return f"{mention(user_id)} can join this voice channel again."


def _list(lines: list[str], *, empty: str) -> str:
    if not lines:
        return empty
    shown = lines[:LIST_LIMIT]
    if len(lines) > LIST_LIMIT:
        shown.append(f"and {len(lines) - LIST_LIMIT} more")
    return "\n".join(shown)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
