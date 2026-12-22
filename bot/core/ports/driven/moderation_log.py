"""Write side: port for the log of what each session's moderator did."""

from abc import ABC, abstractmethod

from bot.core.domain.session import ModerationAction


class ModerationLog(ABC):
    @abstractmethod
    async def record(self, *, session_id: int, action: ModerationAction, actor_id: int, target_id: int) -> None:
        """Record that the moderator (actor) acted on the member (target) now.

        For a transfer, the target is the new moderator.
        """
