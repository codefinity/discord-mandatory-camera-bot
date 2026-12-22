"""Answers the core's questions about Discord, and disconnects members, with discord.py (driven adapter for ChatPlatform).

It is kept apart from the event handlers in adapters/driving/discord/, even
though both use discord.py.
"""

import discord

from bot.core.ports.driven.chat_platform import (
    MOVE_MEMBERS,
    NO_ACCESS,
    ChatPlatform,
    DisconnectReason,
    Disconnection,
    MemberAccess,
    VoiceChannelInfo,
    VoiceMember,
)

# What the bot needs in a session's voice channel: to see it, to post the
# timers in its chat, and to disconnect members. Attribute -> Discord's name.
REQUIRED_PERMISSIONS = {
    "view_channel": "View Channels",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "move_members": MOVE_MEMBERS,
}

# Shown in the server's audit log, beside the bot's name.
AUDIT_LOG_REASONS = {
    DisconnectReason.CAMERA_OFF: "Camera session: their camera stayed off",
    DisconnectReason.KICKED: "Camera session: kicked by the session's moderator",
    DisconnectReason.BANNED: "Camera session: banned by the session's moderator",
}


class DiscordChatPlatform(ChatPlatform):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    async def get_voice_channel(self, channel_id: int) -> VoiceChannelInfo | None:
        channel = self._client.get_channel(channel_id)
        # Stage channels are StageChannel, not VoiceChannel: they aren't supported.
        if not isinstance(channel, discord.VoiceChannel):
            return None
        permissions = channel.permissions_for(channel.guild.me)
        return VoiceChannelInfo(
            channel_id=channel.id,
            guild_id=channel.guild.id,
            name=channel.name,
            missing_permissions=tuple(
                name for attribute, name in REQUIRED_PERMISSIONS.items() if not getattr(permissions, attribute)
            ),
        )

    async def member_access(self, *, guild_id: int, channel_id: int, user_id: int) -> MemberAccess:
        guild = self._client.get_guild(guild_id)
        if guild is None:
            return NO_ACCESS
        member = await _get_member(guild, user_id)
        if member is None:
            return NO_ACCESS
        channel = guild.get_channel(channel_id)
        return MemberAccess(
            is_member=True,
            is_bot=member.bot,
            can_view_channel=isinstance(channel, discord.VoiceChannel) and channel.permissions_for(member).view_channel,
            role_ids=frozenset(role.id for role in member.roles),
        )

    async def voice_members(self, channel_id: int) -> list[VoiceMember]:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return []
        # channel.members comes from the voice states in the cache (the Voice
        # States intent keeps it up to date).
        return [
            VoiceMember(user_id=member.id, is_bot=member.bot, camera_on=member.voice is not None and member.voice.self_video)
            for member in channel.members
        ]

    async def disconnect(self, *, channel_id: int, user_id: int, reason: DisconnectReason) -> Disconnection:
        channel = self._client.get_channel(channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            return Disconnection.NOT_CONNECTED
        member = channel.guild.get_member(user_id)
        # Only from this channel: a member who has moved on to another channel is left alone.
        if member is None or member.voice is None or member.voice.channel is None or member.voice.channel.id != channel_id:
            return Disconnection.NOT_CONNECTED
        try:
            await member.move_to(None, reason=AUDIT_LOG_REASONS[reason])
        except discord.Forbidden:
            return Disconnection.FORBIDDEN
        except discord.NotFound:
            return Disconnection.NOT_CONNECTED
        return Disconnection.DONE


async def _get_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    """Return the member from the cache, or ask Discord. None if they are not in the server."""
    # With the Server Members intent, the cache holds every member once the
    # bot is ready. Asking Discord covers the moments before that.
    member = guild.get_member(user_id)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(user_id)
    except discord.NotFound:
        return None
