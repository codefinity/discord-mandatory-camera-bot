"""Command ports for /camera kick, /camera ban and /camera unban: the moderator acting on a member."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class KickMemberRequest:
    actor_id: int
    """The session's moderator."""
    channel_id: int
    target_id: int


@dataclass(frozen=True)
class BanMemberRequest:
    actor_id: int
    channel_id: int
    target_id: int


@dataclass(frozen=True)
class UnbanMemberRequest:
    actor_id: int
    channel_id: int
    target_id: int


class KickMemberUseCase(ABC):
    @abstractmethod
    async def execute(self, request: KickMemberRequest) -> None:
        """Disconnect the target from the session's voice channel. They may join again.

        Raises NotAVoiceChannel, CannotViewChannel, MissingRole, NoSession,
        NotTheModerator, CannotTargetYourself, NotInChannel, and
        BotLacksPermissions if Discord refuses.
        """


class BanMemberUseCase(ABC):
    @abstractmethod
    async def execute(self, request: BanMemberRequest) -> None:
        """Ban the target from the session, and disconnect them if they are connected.

        Until the session ends or they are unbanned, the bot disconnects them
        whenever they join. Raises NotAVoiceChannel, CannotViewChannel,
        MissingRole, NoSession, NotTheModerator, CannotTargetYourself,
        AlreadyBanned, and BotLacksPermissions if Discord refuses the
        disconnection (the ban stands).
        """


class UnbanMemberUseCase(ABC):
    @abstractmethod
    async def execute(self, request: UnbanMemberRequest) -> None:
        """Lift the target's ban from the session.

        Raises NotAVoiceChannel, CannotViewChannel, MissingRole, NoSession,
        NotTheModerator, CannotTargetYourself, and NotBanned.
        """
