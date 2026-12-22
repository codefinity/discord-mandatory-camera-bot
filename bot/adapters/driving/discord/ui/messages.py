"""Replies and error handling shared by the Discord UI."""

import logging
from typing import TYPE_CHECKING, cast

import discord

from bot.core.domain.errors import (
    AlreadyBanned,
    BotLacksPermissions,
    CannotTargetYourself,
    CannotViewChannel,
    DomainError,
    MissingRole,
    NoSession,
    NotAVoiceChannel,
    NotBanned,
    NotInChannel,
    NotTheModerator,
    SessionAlreadyRunning,
    TargetIsABot,
    TargetLacksRole,
)

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import CameraClient

log = logging.getLogger(__name__)


def client_of(interaction: discord.Interaction) -> "CameraClient":
    return cast("CameraClient", interaction.client)


def channel_of(interaction: discord.Interaction) -> int:
    """The channel a command was used in: for a voice channel's chat, the voice channel."""
    return cast(int, interaction.channel_id)


def mention(user_id: int) -> str:
    """Discord shows it as the member's name. In an embed, or with mentions allowed for no one, it notifies no one."""
    return f"<@{user_id}>"


def listed(names: tuple[str, ...]) -> str:
    """Names in bold, joined with commas and "and"."""
    bold = [f"**{name}**" for name in names]
    return bold[0] if len(bold) == 1 else f"{', '.join(bold[:-1])} and {bold[-1]}"


def explain(error: DomainError) -> str:
    """Tell the member, in plain words, why the bot refused."""
    match error:
        case NotAVoiceChannel():
            return (
                "Use `/camera` in a voice channel's chat: click the speech bubble next to the voice "
                "channel's name, and type it there."
            )
        case CannotViewChannel():
            return "You can't see this voice channel."
        case MissingRole():
            return "Only members with one of the bot's roles can use `/camera`. Ask a server admin if you need one."
        case BotLacksPermissions(missing=missing):
            return (
                f"I can't do that here: I need {listed(missing)} in this voice channel. "
                "Ask a server admin to give my role these permissions in the channel."
            )
        case SessionAlreadyRunning():
            return "This voice channel already has a camera session. `/camera status` shows who moderates it."
        case NoSession():
            return "This voice channel has no camera session. Start one with `/camera start`."
        case NotTheModerator():
            return "Only the session's moderator can do that. `/camera status` shows who it is."
        case CannotTargetYourself():
            return "You can't do that to yourself."
        case NotInChannel():
            return "That member isn't connected to this voice channel."
        case TargetIsABot():
            return "A bot can't moderate a camera session."
        case TargetLacksRole():
            return (
                "That member doesn't have one of the bot's roles, so they can't moderate. "
                "Choose a member who can use `/camera`."
            )
        case AlreadyBanned():
            return "That member is already banned from this session."
        case NotBanned():
            return "That member isn't banned from this session."
        case _:
            return "I couldn't do that."


async def reply(interaction: discord.Interaction, message: str) -> None:
    """Send a reply only the member can see, whether or not the interaction was answered yet."""
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    else:
        await interaction.response.send_message(
            message, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
        )


async def refuse(interaction: discord.Interaction, error: DomainError) -> None:
    await reply(interaction, explain(error))


async def report_failure(interaction: discord.Interaction, error: Exception) -> None:
    """Log an unexpected error and tell the member something went wrong."""
    log.error("Handling an interaction failed", exc_info=error)
    try:
        await reply(interaction, "Something went wrong. Please try again.")
    except discord.HTTPException:
        log.warning("Could not tell the member that something went wrong", exc_info=True)
