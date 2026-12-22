"""Port for what the core needs from Discord: voice channels, who is in them with their camera on, and disconnecting.

Discord owns servers, channels, members, roles, permissions and voice states,
so the core asks for them each time instead of keeping a copy (see
docs/Architecture.md).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

MOVE_MEMBERS = "Move Members"
"""The permission the bot needs in a voice channel to disconnect members from it, as Discord names it."""


@dataclass(frozen=True)
class VoiceChannelInfo:
    """A voice channel the bot can see."""

    channel_id: int
    guild_id: int
    name: str
    missing_permissions: tuple[str, ...]
    """The permissions the bot needs there but lacks, by the names Discord shows, such as "Move Members"."""


@dataclass(frozen=True)
class MemberAccess:
    """What a user is in a server, and whether they can see one of its channels."""

    is_member: bool
    is_bot: bool
    can_view_channel: bool
    """The user is in the server and can see the channel."""
    role_ids: frozenset[int]
    """The member's roles in the server."""


NO_ACCESS = MemberAccess(is_member=False, is_bot=False, can_view_channel=False, role_ids=frozenset())


@dataclass(frozen=True)
class VoiceMember:
    """Someone connected to a voice channel."""

    user_id: int
    is_bot: bool
    camera_on: bool
    """Their camera (video) is on. Screen sharing (Go Live) doesn't count."""


class DisconnectReason(StrEnum):
    """Why the bot disconnects a member, for the server's audit log."""

    CAMERA_OFF = "camera_off"
    KICKED = "kicked"
    BANNED = "banned"


class Disconnection(StrEnum):
    """What came of disconnecting a member."""

    DONE = "done"
    NOT_CONNECTED = "not_connected"
    """They were not connected to that channel (any more)."""
    FORBIDDEN = "forbidden"
    """Discord refused: the bot lacks Move Members in the channel."""


class ChatPlatform(ABC):
    @abstractmethod
    async def get_voice_channel(self, channel_id: int) -> VoiceChannelInfo | None:
        """Return the voice channel, or None if it is not a voice channel the bot can see."""

    @abstractmethod
    async def member_access(self, *, guild_id: int, channel_id: int, user_id: int) -> MemberAccess:
        """Return what the user is in the server, and whether they can see the channel.

        A user who is not in the server, or a server the bot is not in, gets NO_ACCESS.
        """

    @abstractmethod
    async def voice_members(self, channel_id: int) -> list[VoiceMember]:
        """Return everyone connected to the voice channel, bots included; none if the bot cannot see it."""

    @abstractmethod
    async def disconnect(self, *, channel_id: int, user_id: int, reason: DisconnectReason) -> Disconnection:
        """Disconnect the member from the voice channel, if they are connected to it."""
