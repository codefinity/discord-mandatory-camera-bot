"""The session cards: a session as everyone in its voice channel's chat sees it."""

from bot.core.domain.errors import NoSession
from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driving.queries.session import GetSessionRequest, GetSessionUseCase, SessionCard


class GetSession(GetSessionUseCase):
    def __init__(self, *, reader: SessionReader) -> None:
        self._reader = reader

    async def execute(self, request: GetSessionRequest) -> SessionCard:
        # The cards are public in the voice channel's chat, so anyone may see a session.
        card = await self._reader.get_session(request.session_id)
        if card is None:
            raise NoSession
        return card
