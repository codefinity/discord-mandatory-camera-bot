"""Write side: port for storing camera sessions and who moderates them.

The commands use it. Queries read through SessionReader instead (see
docs/Architecture.md, Commands and Queries).
"""

from abc import ABC, abstractmethod

from bot.core.domain.session import NewSession, Session


class SessionRepository(ABC):
    @abstractmethod
    async def add(self, session: NewSession) -> int | None:
        """Save a new active session, moderated by its starter, record when it started, and return its ID.

        Return None, and save nothing, if the channel already has an active
        session: a voice channel has at most one at a time.
        """

    @abstractmethod
    async def get(self, session_id: int) -> Session | None:
        """Return the session, active or ended, or None if there is none with this ID."""

    @abstractmethod
    async def active_in(self, channel_id: int) -> Session | None:
        """Return the voice channel's active session, or None."""

    @abstractmethod
    async def all_active(self) -> list[Session]:
        """Return every active session, oldest first."""

    @abstractmethod
    async def transfer(self, session_id: int, *, from_id: int, to_id: int) -> bool:
        """Make to_id the session's moderator.

        Return False, and change nothing, unless the session is still active and
        still moderated by from_id.
        """

    @abstractmethod
    async def end(self, session_id: int, *, ended_by: int | None) -> bool:
        """End the session, recording when and by whom (None: the bot, because everyone left).

        Return False, and change nothing, if it has already ended.
        """
