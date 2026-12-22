"""The visual timers: a card for each member whose camera is off, counting down in the voice channel's chat.

The card mentions the member, so Discord notifies them, and shows a bar that
empties as their time runs out, the seconds left, and Discord's own live
countdown (a relative timestamp, which each member's app counts down every
second without the bot editing the message). The bot redraws the bar every
TICK seconds. Discord limits how often a bot may edit messages in a channel, so
the redraws never hold up the deadline: they run beside it, and a slow one is
skipped.

The timers drive the countdowns: at a countdown's deadline, its timer runs
ExpireCountdown, which disconnects the member if their camera is still off. The
deadline is stored, so the bot keeps it across restarts (client.on_ready
starts the timers of the running countdowns again). Voice updates wake every
timer (refresh), so a card turns green as soon as its member's camera is on.
"""

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import discord

from bot.adapters.driving.discord.ui.messages import mention
from bot.core.domain.session import CountdownStatus, utc_now
from bot.core.ports.driving.commands.camera import ExpireCountdownRequest
from bot.core.ports.driving.queries.camera import CountdownCard, GetCountdownRequest

if TYPE_CHECKING:
    from bot.adapters.driving.discord.client import CameraClient

log = logging.getLogger(__name__)

CAMERA_EMOJI = "\N{VIDEO CAMERA}"
TICK = 5.0
"""Seconds between redraws of a card's bar."""
RETRY = 2.0
"""Seconds before trying again to disconnect a member, if the last try failed."""
EXPIRY_ATTEMPTS = 5
OUTCOME_SECONDS = 15.0
"""How long a card stays once its member turned their camera on, left, or the session ended."""
KEPT = frozenset({CountdownStatus.DISCONNECTED, CountdownStatus.FAILED})
"""The outcomes whose cards stay in the chat: the moderator may want to see them."""

BAR_CELLS = 10
EMPTY_CELL = "\N{BLACK LARGE SQUARE}"
GREEN, YELLOW, RED = "\N{LARGE GREEN SQUARE}", "\N{LARGE YELLOW SQUARE}", "\N{LARGE RED SQUARE}"


# --- What a card shows ---------------------------------------------------------


def total_seconds(card: CountdownCard) -> int:
    """The member's grace period, in whole seconds: 30."""
    return round((card.deadline - card.started_at).total_seconds())


def seconds_left(card: CountdownCard, now: datetime) -> int:
    left = math.ceil((card.deadline - now).total_seconds())
    return max(0, min(left, total_seconds(card)))


def timer_bar(card: CountdownCard, now: datetime) -> str:
    """Ten squares that go out one by one, green, then yellow, then red."""
    total = total_seconds(card)
    fraction = seconds_left(card, now) / total if total > 0 else 0.0
    lit = math.ceil(fraction * BAR_CELLS)
    colour = GREEN if fraction > 0.5 else YELLOW if fraction > 0.25 else RED
    return colour * lit + EMPTY_CELL * (BAR_CELLS - lit)


def timer_colour(card: CountdownCard, now: datetime) -> discord.Colour:
    total = total_seconds(card)
    fraction = seconds_left(card, now) / total if total > 0 else 0.0
    if fraction > 0.5:
        return discord.Colour.green()
    return discord.Colour.gold() if fraction > 0.25 else discord.Colour.red()


def timer_content(card: CountdownCard) -> str:
    """The message's text: it mentions the member, so Discord notifies them."""
    return f"{mention(card.user_id)}, turn your camera on within {total_seconds(card)} seconds."


def timer_embed(card: CountdownCard, now: datetime) -> discord.Embed:
    embed = discord.Embed(
        title=f"{CAMERA_EMOJI} Turn your camera on",
        description=(
            f"{mention(card.user_id)}, cameras are mandatory in this voice channel. Turn yours on, "
            f"or I'll disconnect you {discord.utils.format_dt(card.deadline, 'R')}.\n\n"
            f"{timer_bar(card, now)}  **{seconds_left(card, now)} s**"
        ),
        colour=timer_colour(card, now),
    )
    embed.set_footer(text="Turn your camera on with the camera button at the bottom of the call.")
    return embed


def outcome_embed(card: CountdownCard) -> discord.Embed:
    """How the countdown ended."""
    who = mention(card.user_id)
    match card.status:
        case CountdownStatus.CAMERA_ON:
            return discord.Embed(
                title="\N{WHITE HEAVY CHECK MARK} Camera on",
                description=f"Thanks, {who}: your camera is on.",
                colour=discord.Colour.green(),
            )
        case CountdownStatus.DISCONNECTED:
            return discord.Embed(
                title="\N{STOPWATCH} Time's up",
                description=f"{who} was disconnected: their camera stayed off for {total_seconds(card)} seconds.",
                colour=discord.Colour.red(),
            )
        case CountdownStatus.FAILED:
            return discord.Embed(
                title="\N{STOPWATCH} Time's up",
                description=(
                    f"{who}'s camera stayed off, but I couldn't disconnect them: I need **Move Members** "
                    "in this voice channel."
                ),
                colour=discord.Colour.orange(),
            )
        case CountdownStatus.ENDED:
            return discord.Embed(
                title=f"{CAMERA_EMOJI} Session ended",
                description=f"The camera session ended, so {who} can stay without a camera.",
                colour=discord.Colour.light_grey(),
            )
        case _:  # LEFT: they left, moved, or were kicked or banned
            return discord.Embed(
                title=f"{CAMERA_EMOJI} No longer in the channel",
                description=f"{who} is no longer in this voice channel.",
                colour=discord.Colour.light_grey(),
            )


# --- The timers -----------------------------------------------------------------


class CountdownTimers:
    """One task per running countdown: it shows the card and, at the deadline, runs ExpireCountdown."""

    def __init__(
        self,
        client: "CameraClient",
        *,
        now: Callable[[], datetime] = utc_now,
        tick: float = TICK,
        retry: float = RETRY,
        outcome_seconds: float = OUTCOME_SECONDS,
    ) -> None:
        self._client = client
        self._now = now
        self._tick = tick
        self._retry = retry
        self._outcome_seconds = outcome_seconds
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._wakes: dict[int, asyncio.Event] = {}

    def track(self, countdown_id: int) -> None:
        """Show the countdown's timer and enforce its deadline, unless that is already happening."""
        if countdown_id in self._tasks:
            return
        wake = asyncio.Event()
        task = asyncio.create_task(self._run(countdown_id, wake), name=f"timer-{countdown_id}")
        self._wakes[countdown_id] = wake
        self._tasks[countdown_id] = task
        # A callback, not a finally in _run: a task cancelled before it starts never runs its body.
        task.add_done_callback(lambda done: self._forget(countdown_id, done))

    def _forget(self, countdown_id: int, task: asyncio.Task[None]) -> None:
        if self._tasks.get(countdown_id) is task:
            del self._tasks[countdown_id]
            self._wakes.pop(countdown_id, None)

    def refresh(self) -> None:
        """Make every timer look at its countdown again now, as something may have closed it."""
        for wake in self._wakes.values():
            wake.set()

    def tracking(self) -> frozenset[int]:
        return frozenset(self._tasks)

    async def wait(self) -> None:
        """Wait until every timer has finished (for tests)."""
        while self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
            await asyncio.sleep(0)  # lets the done callbacks forget the finished timers

    def stop(self) -> None:
        """Stop every timer, when the bot shuts down. The countdowns stay stored, and resume at the next start."""
        for task in self._tasks.values():
            task.cancel()

    async def _run(self, countdown_id: int, wake: asyncio.Event) -> None:
        try:
            await self._show(countdown_id, wake)
        except Exception:
            log.exception("The timer of countdown %s failed", countdown_id)

    async def _show(self, countdown_id: int, wake: asyncio.Event) -> None:
        card = await self._card(countdown_id)
        if card is None or card.status is not CountdownStatus.RUNNING:
            return
        message = await self._post(card)
        next_draw = self._now() + timedelta(seconds=self._tick)
        redraw: asyncio.Task[None] | None = None
        attempts = 0
        try:
            while True:
                # Cleared before reading, so a refresh during the read isn't lost.
                wake.clear()
                card = await self._card(countdown_id)
                if card is None or card.status is not CountdownStatus.RUNNING:
                    break
                now = self._now()
                left = (card.deadline - now).total_seconds()
                if left <= 0:
                    if attempts >= EXPIRY_ATTEMPTS:
                        log.error("Gave up on countdown %s after %s tries; it resumes at the next start", countdown_id, attempts)
                        return
                    if attempts:
                        await asyncio.sleep(self._retry)
                    attempts += 1
                    await self._expire(countdown_id)
                    continue
                if message is not None and now >= next_draw and (redraw is None or redraw.done()):
                    redraw = asyncio.create_task(self._edit(message, embed=timer_embed(card, now)))
                    next_draw = now + timedelta(seconds=self._tick)
                await _wait(wake, min(self._tick, left))
        finally:
            if redraw is not None and not redraw.done():
                redraw.cancel()
        if message is not None and card is not None:
            await self._finish(message, card)

    async def _card(self, countdown_id: int) -> CountdownCard | None:
        return await self._client.use_cases.get_countdown.execute(GetCountdownRequest(countdown_id=countdown_id))

    async def _expire(self, countdown_id: int) -> None:
        try:
            # Not under client.state_lock: disconnecting asks Discord, which
            # may be slow, and the other changes must not wait for it.
            await self._client.use_cases.expire_countdown.execute(ExpireCountdownRequest(countdown_id=countdown_id))
        except Exception:
            # Such as Discord failing for a moment. The loop tries again.
            log.exception("Enforcing countdown %s failed", countdown_id)

    async def _post(self, card: CountdownCard) -> discord.Message | None:
        """Post the card in the voice channel's chat. Without it the deadline still holds: the card is a courtesy."""
        channel = self._client.get_channel(card.channel_id)
        if channel is None or not hasattr(channel, "send"):
            log.warning("Can't show the timer of countdown %s: channel %s is gone", card.countdown_id, card.channel_id)
            return None
        try:
            return await channel.send(
                timer_content(card),
                embed=timer_embed(card, self._now()),
                # Notify the member the card is for, and no one else.
                allowed_mentions=discord.AllowedMentions(users=[discord.Object(card.user_id)], everyone=False, roles=False),
            )
        except discord.HTTPException:
            log.warning("Couldn't post the timer of countdown %s", card.countdown_id, exc_info=True)
            return None

    async def _edit(self, message: discord.Message, *, embed: discord.Embed) -> None:
        try:
            await message.edit(embed=embed)
        except discord.HTTPException:
            log.debug("Couldn't redraw a timer", exc_info=True)

    async def _finish(self, message: discord.Message, card: CountdownCard) -> None:
        delete_after = None if card.status in KEPT else self._outcome_seconds
        try:
            await message.edit(content=None, embed=outcome_embed(card), delete_after=delete_after)
        except discord.HTTPException:
            log.warning("Couldn't show how countdown %s ended", card.countdown_id, exc_info=True)


async def _wait(event: asyncio.Event, timeout: float) -> None:
    """Wait until the event is set, or the timeout passes."""
    try:
        await asyncio.wait_for(event.wait(), timeout)
    except TimeoutError:
        pass
