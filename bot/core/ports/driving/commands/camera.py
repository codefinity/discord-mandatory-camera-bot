"""Command ports for enforcing cameras: Discord's voice updates, countdowns running out, and catching up after a restart.

These are not members' commands: Discord's events and the bot's own timers
drive them.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class TrackVoiceStateRequest:
    """A member's voice state changed: they joined, left or moved, or turned their camera on or off."""

    guild_id: int
    user_id: int
    is_bot: bool
    channel_id: int | None
    """The voice channel they are connected to now, or None if they left."""
    previous_channel_id: int | None
    """The voice channel they were connected to before, or None if they just joined."""
    camera_on: bool


@dataclass(frozen=True)
class ExpireCountdownRequest:
    countdown_id: int


class TrackVoiceStateUseCase(ABC):
    @abstractmethod
    async def execute(self, request: TrackVoiceStateRequest) -> int | None:
        """Apply the session rules to the change, and return the ID of the countdown it started, if any.

        Leaving a session's channel closes the member's countdown there, and
        ends the session if no one but bots is left. In a session's channel, a
        banned member is disconnected; a camera turned on closes the member's
        countdown; a camera off starts one, unless one is running.
        """


class ExpireCountdownUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ExpireCountdownRequest) -> None:
        """At its deadline, disconnect the member if their camera is still off, and close the countdown.

        Does nothing to a countdown that is closed or whose deadline hasn't come.
        Discord's voice state decides, not the stored one: a member whose camera
        is on, or who has left, is never disconnected.
        """


class SyncSessionsUseCase(ABC):
    @abstractmethod
    async def execute(self) -> None:
        """Bring every active session up to date with Discord, after the bot (re)connects.

        It may have missed voice updates while it was offline. Sessions whose
        channel is gone or has no one but bots in it end. Countdowns of members
        who left or turned their camera on close; members with their camera
        off and no countdown get one; banned members are disconnected.
        Countdowns that kept running keep their deadline.
        """
