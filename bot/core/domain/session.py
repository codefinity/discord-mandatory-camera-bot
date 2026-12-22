"""A camera session, and the countdowns of the members whose camera is off.

While a session runs in a voice channel, every member connected to it must
have their camera on. A member whose camera is off (when the session starts,
when they join, or when they turn it off) has a countdown: CAMERA_GRACE_PERIOD
to turn it on, or the bot disconnects them from the channel. Bots are exempt,
because they have no camera.

The member who starts a session is its moderator, until they hand moderation to
another member in the channel. The moderator may kick members (disconnect them)
and ban them from the session (disconnect them whenever they join, until the
session ends or they are unbanned).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from bot.core.domain.errors import CannotTargetYourself, NotTheModerator

CAMERA_GRACE_PERIOD = timedelta(seconds=30)
"""How long a member whose camera is off has to turn it on, as asked."""


def utc_now() -> datetime:
    """The current time, in UTC. Use cases take it as a parameter, so tests can set the time."""
    return datetime.now(UTC)


class CountdownStatus(StrEnum):
    """Where a member's countdown is. Only a running countdown can still lead to a disconnection."""

    RUNNING = "running"
    """The member's camera is off, and their time to turn it on has not run out."""
    CAMERA_ON = "camera_on"
    """They turned their camera on in time."""
    LEFT = "left"
    """They left the channel (or moved, or the moderator kicked or banned them) in time."""
    DISCONNECTED = "disconnected"
    """Their time ran out with the camera off, and the bot disconnected them."""
    FAILED = "failed"
    """Their time ran out with the camera off, but the bot could not disconnect them (no Move Members)."""
    ENDED = "ended"
    """The session ended first."""


class ModerationAction(StrEnum):
    """What a session's moderator did, kept in the session's moderation log."""

    KICK = "kick"
    BAN = "ban"
    UNBAN = "unban"
    TRANSFER = "transfer"


@dataclass(frozen=True)
class NewSession:
    """A session as it starts, before the repository gives it an ID. Its starter is its moderator."""

    guild_id: int
    channel_id: int
    """The voice channel where cameras are mandatory."""
    started_by: int


@dataclass(frozen=True)
class Session:
    session_id: int
    guild_id: int
    channel_id: int
    moderator_id: int
    started_by: int
    is_active: bool
    """False once it has ended."""

    def require_moderator(self, user_id: int) -> None:
        """Raise NotTheModerator unless the user is the session's moderator."""
        if user_id != self.moderator_id:
            raise NotTheModerator


@dataclass(frozen=True)
class NewCountdown:
    """A member's countdown as it starts: their camera is off."""

    session_id: int
    user_id: int
    started_at: datetime  # UTC
    deadline: datetime  # UTC: when the bot disconnects them if their camera is still off

    @classmethod
    def starting(
        cls, *, session_id: int, user_id: int, now: datetime, grace: timedelta = CAMERA_GRACE_PERIOD
    ) -> "NewCountdown":
        return cls(session_id=session_id, user_id=user_id, started_at=now, deadline=now + grace)


@dataclass(frozen=True)
class Countdown:
    countdown_id: int
    session_id: int
    user_id: int
    started_at: datetime  # UTC
    deadline: datetime  # UTC
    status: CountdownStatus

    def has_run_out(self, now: datetime) -> bool:
        return now >= self.deadline


def require_someone_else(actor_id: int, target_id: int) -> None:
    """Raise CannotTargetYourself if the moderator named themselves."""
    if actor_id == target_id:
        raise CannotTargetYourself
