"""Query ports for the session cards and /camera status."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.ports.driving.queries.camera import CountdownCard


@dataclass(frozen=True)
class GetSessionRequest:
    session_id: int


@dataclass(frozen=True)
class GetSessionStatusRequest:
    actor_id: int
    channel_id: int
    """The voice channel whose chat /camera status was used in."""


@dataclass(frozen=True)
class SessionCard:
    """A camera session, as its cards in the voice channel's chat show it."""

    session_id: int
    guild_id: int
    channel_id: int
    moderator_id: int
    started_by: int
    started_at: datetime  # UTC
    ended_at: datetime | None  # UTC
    ended_by: int | None
    """Who ended it, or None if it is running, or ended because everyone left."""


@dataclass(frozen=True)
class BannedMember:
    user_id: int
    banned_by: int
    banned_at: datetime  # UTC


@dataclass(frozen=True)
class SessionStatus:
    """A running session, with the members on a countdown and those banned."""

    session: SessionCard
    countdowns: tuple[CountdownCard, ...]
    """The running countdowns, soonest deadline first."""
    banned: tuple[BannedMember, ...]
    """The members banned now, in the order they were banned."""
    kicks: int
    """How many times the moderators kicked someone."""
    disconnects: int
    """How many times the bot disconnected someone whose camera stayed off."""


class GetSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetSessionRequest) -> SessionCard:
        """Return the session, active or ended. Raises NoSession if there is none with this ID."""


class GetSessionStatusUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetSessionStatusRequest) -> SessionStatus:
        """Return the voice channel's running session, for a member with an allowed role.

        Raises NotAVoiceChannel, CannotViewChannel, MissingRole, and NoSession.
        """
