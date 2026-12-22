"""Steps the commands share to enforce cameras: starting and closing countdowns, and ending sessions."""

from collections.abc import Iterable
from datetime import datetime, timedelta

from bot.core.domain.session import CountdownStatus, NewCountdown
from bot.core.ports.driven.chat_platform import VoiceMember
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.session_repository import SessionRepository


def people(members: Iterable[VoiceMember]) -> dict[int, VoiceMember]:
    """The members connected who aren't bots, by user ID. Bots have no camera, so the rules don't apply to them."""
    return {member.user_id: member for member in members if not member.is_bot}


async def start_countdown(
    countdowns: CountdownRepository, *, session_id: int, user_id: int, now: datetime, grace: timedelta
) -> int | None:
    """Give the member grace to turn their camera on, and return the countdown's ID.

    Return None if they already have a running countdown in the session: it
    keeps its deadline.
    """
    return await countdowns.start(NewCountdown.starting(session_id=session_id, user_id=user_id, now=now, grace=grace))


async def close_countdown(
    countdowns: CountdownRepository, *, session_id: int, user_id: int, status: CountdownStatus
) -> None:
    """Close the member's running countdown in the session, if they have one."""
    running = await countdowns.running_for(session_id, user_id)
    if running is not None:
        await countdowns.close(running.countdown_id, status)


async def end_session(
    sessions: SessionRepository, countdowns: CountdownRepository, session_id: int, *, ended_by: int | None
) -> bool:
    """End the session and close its running countdowns. Return False if it had already ended."""
    ended = await sessions.end(session_id, ended_by=ended_by)
    # Also when it had ended: a countdown started while it was ending must not run on.
    await countdowns.close_running(session_id, CountdownStatus.ENDED)
    return ended
