"""The visual timers to show: the running countdowns of a session that just started, or of every session after a restart."""

from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driving.queries.camera import (
    CountdownCard,
    ListRunningCountdownsRequest,
    ListRunningCountdownsUseCase,
)


class ListRunningCountdowns(ListRunningCountdownsUseCase):
    def __init__(self, *, reader: SessionReader) -> None:
        self._reader = reader

    async def execute(self, request: ListRunningCountdownsRequest) -> list[CountdownCard]:
        return await self._reader.running_countdowns(request.session_id)
