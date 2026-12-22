"""Discord's voice updates and reconnections, handed to the core (driving adapter).

A voice update says that a member joined, left or moved, or changed their
camera, microphone, sound or screen sharing. Only joining, leaving, moving and
the camera matter here.
"""

from typing import TYPE_CHECKING

import discord

from bot.core.ports.driving.commands.camera import TrackVoiceStateRequest
from bot.core.ports.driving.queries.camera import ListRunningCountdownsRequest

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import CameraClient


def voice_request(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
) -> TrackVoiceStateRequest | None:
    """The change for the core, or None if it changes neither the member's channel nor their camera."""
    previous_channel_id = before.channel.id if before.channel is not None else None
    channel_id = after.channel.id if after.channel is not None else None
    if previous_channel_id == channel_id and before.self_video == after.self_video:
        return None  # Muted, deafened, or started sharing their screen: none of the bot's business.
    return TrackVoiceStateRequest(
        guild_id=member.guild.id,
        user_id=member.id,
        is_bot=member.bot,
        channel_id=channel_id,
        previous_channel_id=previous_channel_id,
        camera_on=after.self_video,
    )


async def track_voice_state(
    client: "CameraClient", member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
) -> None:
    """Apply the session rules to a voice update, start a timer if needed, and let the other timers look again."""
    request = voice_request(member, before, after)
    if request is None:
        return
    # One change at a time: two updates of the same member (camera off, then
    # on) must not overtake each other.
    async with client.state_lock:
        countdown_id = await client.use_cases.track_voice_state.execute(request)
    if countdown_id is not None:
        client.timers.track(countdown_id)
    client.timers.refresh()


async def resume_sessions(client: "CameraClient") -> None:
    """After (re)connecting: catch up with what changed in the sessions' channels, and show every running timer."""
    async with client.state_lock:
        await client.use_cases.sync_sessions.execute()
    for countdown in await client.use_cases.list_running_countdowns.execute(ListRunningCountdownsRequest()):
        client.timers.track(countdown.countdown_id)  # Timers still running keep going as they are.
    client.timers.refresh()
