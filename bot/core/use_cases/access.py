"""Checks shared by the use cases: which channel, who may use the bot, and who moderates a session.

Every check asks Discord through ChatPlatform when it runs, because Discord
owns servers, channels, roles and permissions. The checks live here, in the
core, and not in the driving adapter: a slash command alone proves nothing.
"""

from bot.core.domain.errors import BotLacksPermissions, CannotViewChannel, MissingRole, NoSession, NotAVoiceChannel
from bot.core.domain.session import Session
from bot.core.ports.driven.chat_platform import ChatPlatform, VoiceChannelInfo
from bot.core.ports.driven.session_repository import SessionRepository


async def require_voice_channel(platform: ChatPlatform, channel_id: int) -> VoiceChannelInfo:
    """Return the voice channel, or raise NotAVoiceChannel if it isn't one the bot can see.

    The commands are used in a voice channel's chat, where Discord gives the
    voice channel's ID as the interaction's channel.
    """
    channel = await platform.get_voice_channel(channel_id)
    if channel is None:
        raise NotAVoiceChannel
    return channel


async def has_allowed_role(
    platform: ChatPlatform, allowed_role_ids: frozenset[int], *, channel: VoiceChannelInfo, user_id: int
) -> bool:
    """Whether the user is a member of the channel's server with one of the allowed roles."""
    access = await platform.member_access(guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id)
    return access.is_member and bool(access.role_ids & allowed_role_ids)


async def require_allowed(
    platform: ChatPlatform, allowed_role_ids: frozenset[int], *, channel: VoiceChannelInfo, user_id: int
) -> None:
    """Raise CannotViewChannel unless the user can see the channel, and MissingRole unless they have an allowed role.

    Only members with one of the allowed roles (ALLOWED_ROLE_IDS) may use the
    bot: start sessions, moderate them, and see their status.
    """
    access = await platform.member_access(guild_id=channel.guild_id, channel_id=channel.channel_id, user_id=user_id)
    if not access.can_view_channel:
        raise CannotViewChannel
    if not access.role_ids & allowed_role_ids:
        raise MissingRole


def require_bot_permissions(channel: VoiceChannelInfo) -> None:
    """Raise BotLacksPermissions unless the bot can post timers in the channel's chat and disconnect members."""
    if channel.missing_permissions:
        raise BotLacksPermissions(channel.missing_permissions)


async def require_session(sessions: SessionRepository, channel_id: int) -> Session:
    """Return the voice channel's active session, or raise NoSession."""
    session = await sessions.active_in(channel_id)
    if session is None:
        raise NoSession
    return session


async def require_moderated_session(
    platform: ChatPlatform,
    sessions: SessionRepository,
    allowed_role_ids: frozenset[int],
    *,
    channel_id: int,
    actor_id: int,
) -> tuple[VoiceChannelInfo, Session]:
    """Return the channel and its active session, if the actor is its moderator and still has an allowed role.

    Raises NotAVoiceChannel, CannotViewChannel, MissingRole, NoSession and
    NotTheModerator. A moderator whose role was taken away can no longer use
    the bot, so they can't moderate either.
    """
    channel = await require_voice_channel(platform, channel_id)
    await require_allowed(platform, allowed_role_ids, channel=channel, user_id=actor_id)
    session = await require_session(sessions, channel.channel_id)
    session.require_moderator(actor_id)
    return channel, session
