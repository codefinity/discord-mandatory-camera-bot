"""Write side: port for storing members' countdowns: the time they have to turn their camera on."""

from abc import ABC, abstractmethod

from bot.core.domain.session import Countdown, CountdownStatus, NewCountdown


class CountdownRepository(ABC):
    @abstractmethod
    async def start(self, countdown: NewCountdown) -> int | None:
        """Save a running countdown, and return its ID.

        Return None, and save nothing, if the member already has a running
        countdown in the session: a member has at most one at a time.
        """

    @abstractmethod
    async def get(self, countdown_id: int) -> Countdown | None:
        """Return the countdown, running or closed, or None if there is none with this ID."""

    @abstractmethod
    async def running_for(self, session_id: int, user_id: int) -> Countdown | None:
        """Return the member's running countdown in the session, or None."""

    @abstractmethod
    async def running_in(self, session_id: int) -> list[Countdown]:
        """Return the session's running countdowns, oldest first."""

    @abstractmethod
    async def close(self, countdown_id: int, status: CountdownStatus) -> bool:
        """Close a running countdown with how it ended, and record when.

        Return False, and change nothing, if it is no longer running: something
        else closed it first.
        """

    @abstractmethod
    async def close_running(self, session_id: int, status: CountdownStatus) -> None:
        """Close every running countdown of the session with the same status, such as ENDED."""
