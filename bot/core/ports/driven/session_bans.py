"""Write side: port for the members banned from a session, whom the bot disconnects whenever they join."""

from abc import ABC, abstractmethod


class SessionBans(ABC):
    @abstractmethod
    async def ban(self, *, session_id: int, user_id: int, banned_by: int) -> bool:
        """Ban the member from the session, and record who did it and when.

        Return False, and change nothing, if they are already banned from it.
        """

    @abstractmethod
    async def lift(self, *, session_id: int, user_id: int, lifted_by: int) -> bool:
        """Lift the member's ban from the session, and record who did it and when.

        Return False, and change nothing, if they are not banned from it.
        """

    @abstractmethod
    async def is_banned(self, *, session_id: int, user_id: int) -> bool:
        """Whether the member is banned from the session now."""
