"""Query ports for the visual timers: each member's countdown, as their timer card shows it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.session import CountdownStatus


@dataclass(frozen=True)
class GetCountdownRequest:
    countdown_id: int


@dataclass(frozen=True)
class ListRunningCountdownsRequest:
    session_id: int | None = None
    """Only this session's countdowns, or every session's if None."""


@dataclass(frozen=True)
class CountdownCard:
    """A member's countdown, as their timer card in the voice channel's chat shows it."""

    countdown_id: int
    session_id: int
    guild_id: int
    channel_id: int
    """The session's voice channel: the card goes in its chat."""
    user_id: int
    started_at: datetime  # UTC
    deadline: datetime  # UTC
    status: CountdownStatus


class GetCountdownUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetCountdownRequest) -> CountdownCard | None:
        """Return the countdown, running or closed, or None if there is none with this ID."""


class ListRunningCountdownsUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ListRunningCountdownsRequest) -> list[CountdownCard]:
        """Return the running countdowns, soonest deadline first: the timers to show."""
