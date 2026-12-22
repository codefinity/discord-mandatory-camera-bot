"""Command ports for /camera start, /camera stop and /camera transfer: a session, and who moderates it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StartSessionRequest:
    actor_id: int
    """The member starting the session, who becomes its moderator."""
    channel_id: int
    """The voice channel whose chat /camera start was used in."""


@dataclass(frozen=True)
class EndSessionRequest:
    actor_id: int
    channel_id: int


@dataclass(frozen=True)
class TransferModerationRequest:
    actor_id: int
    """The session's moderator."""
    channel_id: int
    target_id: int
    """The member who becomes the moderator."""


class StartSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: StartSessionRequest) -> int:
        """Start a camera session in the voice channel, moderated by the actor, and return its ID.

        Everyone connected to the channel with their camera off, bots aside,
        gets a countdown. Raises NotAVoiceChannel, CannotViewChannel, MissingRole
        unless the member has an allowed role, BotLacksPermissions, and
        SessionAlreadyRunning.
        """


class EndSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: EndSessionRequest) -> int:
        """End the voice channel's session, closing its running countdowns, and return its ID.

        Raises NotAVoiceChannel, CannotViewChannel, MissingRole, NoSession, and
        NotTheModerator.
        """


class TransferModerationUseCase(ABC):
    @abstractmethod
    async def execute(self, request: TransferModerationRequest) -> int:
        """Make the target the session's moderator, and return the session's ID.

        The target must be connected to the channel, not be a bot, and have an
        allowed role. Raises NotAVoiceChannel, CannotViewChannel, MissingRole,
        NoSession, NotTheModerator, CannotTargetYourself, NotInChannel,
        TargetIsABot, and TargetLacksRole.
        """
