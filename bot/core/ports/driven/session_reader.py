"""Read side: port for the read models the queries return.

The implementation reads the tables the write side keeps, with plain SQL, and
returns read models straight from the rows: no domain entities, and nothing is
ever changed (see docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.ports.driving.queries.camera import CountdownCard
from bot.core.ports.driving.queries.session import SessionCard, SessionStatus


class SessionReader(ABC):
    @abstractmethod
    async def get_session(self, session_id: int) -> SessionCard | None:
        """Return the session, active or ended, or None if there is none with this ID."""

    @abstractmethod
    async def status_in(self, channel_id: int) -> SessionStatus | None:
        """Return the voice channel's active session with its running countdowns, bans and tallies, or None."""

    @abstractmethod
    async def get_countdown(self, countdown_id: int) -> CountdownCard | None:
        """Return the countdown, running or closed, or None if there is none with this ID."""

    @abstractmethod
    async def running_countdowns(self, session_id: int | None = None) -> list[CountdownCard]:
        """Return the running countdowns of the session, or of every session if None, soonest deadline first."""
