"""Fake discord.py objects, for testing the Discord UI's flows without a connection to Discord."""

import asyncio
from types import SimpleNamespace

import discord

from tests.fakes import GUILD_ID


class FakeTimers:
    """Records which timers the UI starts and when it asks them to look again."""

    def __init__(self) -> None:
        self.tracked: list[int] = []
        self.refreshes = 0

    def track(self, countdown_id: int) -> None:
        self.tracked.append(countdown_id)

    def refresh(self) -> None:
        self.refreshes += 1


class FakeSentMessage:
    """A message the bot sent: records its edits."""

    def __init__(self, content, kwargs) -> None:
        self.content = content
        self.kwargs = kwargs
        self.edits: list[dict] = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs)

    @property
    def last(self) -> dict:
        return self.edits[-1] if self.edits else {"embed": self.kwargs["embed"]}


class FakeVoiceChat:
    """A voice channel's chat, as the timers send to it."""

    def __init__(self, channel_id: int) -> None:
        self.id = channel_id
        self.sent: list[FakeSentMessage] = []
        self.fail_with: Exception | None = None

    async def send(self, content=None, **kwargs):
        if self.fail_with is not None:
            raise self.fail_with
        message = FakeSentMessage(content, kwargs)
        self.sent.append(message)
        return message


class FakeClient:
    """The parts of CameraClient that the UI uses."""

    def __init__(self, use_cases, *channels) -> None:
        self.use_cases = use_cases
        self.timers = FakeTimers()
        self.state_lock = asyncio.Lock()
        self.channels = {channel.id: channel for channel in channels}

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


class FakeResponse:
    def __init__(self) -> None:
        self.deferred: dict | None = None
        self.sent: list[tuple[str | None, dict]] = []

    def is_done(self) -> bool:
        return self.deferred is not None or bool(self.sent)

    async def defer(self, **kwargs):
        self.deferred = kwargs

    async def send_message(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class FakeFollowup:
    def __init__(self) -> None:
        self.sent: list[tuple[str | None, dict]] = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class FakeInteraction:
    """A member's slash command in a channel's chat in a server."""

    def __init__(self, client: FakeClient, user_id: int, *, channel_id: int) -> None:
        self.client = client
        self.user = SimpleNamespace(id=user_id)
        self.channel_id = channel_id
        self.guild = SimpleNamespace(id=GUILD_ID)
        self.response = FakeResponse()
        self.followup = FakeFollowup()

    @property
    def answers(self) -> list[tuple[str | None, dict]]:
        """Every reply, in order: the response, then the follow-ups."""
        return self.response.sent + self.followup.sent


def http_error(status: int = 500, message: str = "Discord is having a moment") -> discord.HTTPException:
    return discord.HTTPException(SimpleNamespace(status=status, reason="Error"), message)
