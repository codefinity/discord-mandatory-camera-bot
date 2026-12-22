"""The ChatPlatform adapter over discord.py's objects, faked: voice channels, members' roles and cameras, disconnecting."""

import asyncio
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driven.discord.chat_platform import AUDIT_LOG_REASONS, DiscordChatPlatform
from bot.core.ports.driven.chat_platform import (
    NO_ACCESS,
    DisconnectReason,
    Disconnection,
    MemberAccess,
    VoiceChannelInfo,
    VoiceMember,
)

GUILD_ID = 1
VOICE_ID, OTHER_VOICE_ID, LOCKED_VOICE_ID, TEXT_ID, STAGE_ID = 10, 11, 12, 20, 30
ROLE_ID = 700
HOST_ID, MEMBER_ID, MUSIC_BOT_ID, NEWCOMER_ID, STRANGER_ID = 100, 200, 300, 400, 999


def response(status, reason):
    return SimpleNamespace(status=status, reason=reason)


class Member:
    def __init__(self, member_id, *, roles=(), bot=False) -> None:
        self.id = member_id
        self.bot = bot
        self.roles = [SimpleNamespace(id=GUILD_ID)] + [SimpleNamespace(id=role) for role in roles]  # @everyone first
        self.voice = None
        self.moves: list[tuple[object, str | None]] = []
        self.refuse_with: Exception | None = None

    def connect(self, channel, *, camera_on=False):
        self.voice = SimpleNamespace(channel=channel, self_video=camera_on)

    async def move_to(self, channel, *, reason=None):
        if self.refuse_with is not None:
            raise self.refuse_with
        self.moves.append((channel, reason))
        self.voice = None


class Seen:
    """permissions_for(): everything for everyone, or nothing for the members named; the bot's own, as given."""

    def __init__(self, *, hidden_from=(), bot_lacks=()) -> None:
        self.hidden_from = set(hidden_from)
        self.bot_lacks = bot_lacks

    def permissions_for(self, obj):
        if obj is self.guild.me:
            granted = {"view_channel", "send_messages", "embed_links", "move_members"} - set(self.bot_lacks)
            return discord.Permissions(**dict.fromkeys(granted, True))
        return discord.Permissions(view_channel=getattr(obj, "id", None) not in self.hidden_from)


class FakeVoice(Seen, discord.VoiceChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild

    @property
    def members(self):
        return [m for m in self.guild.cached.values() if m.voice is not None and m.voice.channel is self]


class FakeText(Seen, discord.TextChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild


class FakeStage(Seen, discord.StageChannel):
    def __init__(self, channel_id, name, guild, **kwargs) -> None:
        Seen.__init__(self, **kwargs)
        self.id, self.name, self.guild = channel_id, name, guild


class FakeGuild:
    def __init__(self) -> None:
        self.id = GUILD_ID
        self.me = object()  # the bot's own member
        self.cached = {
            HOST_ID: Member(HOST_ID, roles=[ROLE_ID]),
            MEMBER_ID: Member(MEMBER_ID),
            MUSIC_BOT_ID: Member(MUSIC_BOT_ID, bot=True),
        }
        self.fetchable = {NEWCOMER_ID: Member(NEWCOMER_ID, roles=[ROLE_ID])}  # not in the cache yet
        self.channels = {
            VOICE_ID: FakeVoice(VOICE_ID, "Lounge", self),
            OTHER_VOICE_ID: FakeVoice(OTHER_VOICE_ID, "Study room", self, hidden_from={MEMBER_ID}),
            LOCKED_VOICE_ID: FakeVoice(LOCKED_VOICE_ID, "Cinema", self, bot_lacks=("embed_links", "move_members")),
            TEXT_ID: FakeText(TEXT_ID, "general", self),
            STAGE_ID: FakeStage(STAGE_ID, "Town hall", self),
        }

    def get_member(self, user_id):
        return self.cached.get(user_id)

    async def fetch_member(self, user_id):
        if user_id not in self.fetchable:
            raise discord.NotFound(response(404, "Not Found"), "Unknown Member")
        return self.fetchable[user_id]

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


class FakeClient:
    def __init__(self, guild: FakeGuild) -> None:
        self.guild = guild

    def get_channel(self, channel_id):
        return self.guild.get_channel(channel_id)

    def get_guild(self, guild_id):
        return self.guild if guild_id == self.guild.id else None


@pytest.fixture
def guild():
    return FakeGuild()


@pytest.fixture
def platform(guild):
    return DiscordChatPlatform(FakeClient(guild))


def test_only_voice_channels_count(platform):
    assert asyncio.run(platform.get_voice_channel(VOICE_ID)) == VoiceChannelInfo(
        VOICE_ID, GUILD_ID, "Lounge", missing_permissions=()
    )
    for channel_id in (TEXT_ID, STAGE_ID, 404):
        assert asyncio.run(platform.get_voice_channel(channel_id)) is None


def test_the_permissions_the_bot_lacks_are_named(platform):
    channel = asyncio.run(platform.get_voice_channel(LOCKED_VOICE_ID))

    assert channel.missing_permissions == ("Embed Links", "Move Members")


def test_member_access_gives_roles_and_whether_they_see_the_channel(platform):
    def access(user_id, channel_id=VOICE_ID, guild_id=GUILD_ID):
        return asyncio.run(platform.member_access(guild_id=guild_id, channel_id=channel_id, user_id=user_id))

    assert access(HOST_ID) == MemberAccess(
        is_member=True, is_bot=False, can_view_channel=True, role_ids=frozenset({GUILD_ID, ROLE_ID})
    )
    assert access(MEMBER_ID, OTHER_VOICE_ID).can_view_channel is False
    assert access(MEMBER_ID, TEXT_ID).can_view_channel is False  # not a voice channel
    assert access(MUSIC_BOT_ID).is_bot is True
    assert access(NEWCOMER_ID).role_ids == {GUILD_ID, ROLE_ID}  # asked Discord
    assert access(STRANGER_ID) == NO_ACCESS
    assert access(HOST_ID, guild_id=2) == NO_ACCESS


def test_voice_members_says_who_is_connected_with_their_camera(platform, guild):
    lounge = guild.channels[VOICE_ID]
    guild.cached[HOST_ID].connect(lounge, camera_on=True)
    guild.cached[MEMBER_ID].connect(lounge)
    guild.cached[MUSIC_BOT_ID].connect(guild.channels[OTHER_VOICE_ID])

    assert asyncio.run(platform.voice_members(VOICE_ID)) == [
        VoiceMember(HOST_ID, is_bot=False, camera_on=True),
        VoiceMember(MEMBER_ID, is_bot=False, camera_on=False),
    ]
    assert asyncio.run(platform.voice_members(OTHER_VOICE_ID)) == [VoiceMember(MUSIC_BOT_ID, True, False)]
    assert asyncio.run(platform.voice_members(TEXT_ID)) == []


@pytest.mark.parametrize("reason", list(DisconnectReason))
def test_disconnect_disconnects_a_member_from_the_channel_with_a_reason_for_the_audit_log(platform, guild, reason):
    member = guild.cached[MEMBER_ID]
    member.connect(guild.channels[VOICE_ID])

    result = asyncio.run(platform.disconnect(channel_id=VOICE_ID, user_id=MEMBER_ID, reason=reason))

    assert result is Disconnection.DONE
    assert member.moves == [(None, AUDIT_LOG_REASONS[reason])]


def test_disconnect_leaves_alone_a_member_who_is_elsewhere(platform, guild):
    member = guild.cached[MEMBER_ID]
    member.connect(guild.channels[OTHER_VOICE_ID])

    def disconnect(user_id):
        return asyncio.run(platform.disconnect(channel_id=VOICE_ID, user_id=user_id, reason=DisconnectReason.KICKED))

    assert disconnect(MEMBER_ID) is Disconnection.NOT_CONNECTED
    assert disconnect(HOST_ID) is Disconnection.NOT_CONNECTED  # not connected at all
    assert disconnect(STRANGER_ID) is Disconnection.NOT_CONNECTED
    assert member.moves == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (discord.Forbidden(response(403, "Forbidden"), "Missing Permissions"), Disconnection.FORBIDDEN),
        (discord.NotFound(response(404, "Not Found"), "Unknown Member"), Disconnection.NOT_CONNECTED),
    ],
)
def test_disconnect_reports_what_discord_refused(platform, guild, error, expected):
    member = guild.cached[MEMBER_ID]
    member.connect(guild.channels[VOICE_ID])
    member.refuse_with = error

    assert asyncio.run(platform.disconnect(channel_id=VOICE_ID, user_id=MEMBER_ID, reason=DisconnectReason.CAMERA_OFF)) is expected
