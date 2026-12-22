"""The visual timer: a member's countdown, as their timer card shows it."""

from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driving.queries.camera import CountdownCard, GetCountdownRequest, GetCountdownUseCase


class GetCountdown(GetCountdownUseCase):
    def __init__(self, *, reader: SessionReader) -> None:
        self._reader = reader

    async def execute(self, request: GetCountdownRequest) -> CountdownCard | None:
        # The bot's own timers ask, not a member: the card is public in the channel's chat.
        return await self._reader.get_countdown(request.countdown_id)
