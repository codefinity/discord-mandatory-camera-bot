"""Fake driven ports, for testing use cases without Discord or a database."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from bot.core.domain.session import (
    CAMERA_GRACE_PERIOD,
    Countdown,
    CountdownStatus,
    ModerationAction,
    NewCountdown,
    NewSession,
    Session,
)
from bot.core.ports.driven.chat_platform import (
    MOVE_MEMBERS,
    NO_ACCESS,
    ChatPlatform,
    DisconnectReason,
    Disconnection,
    MemberAccess,
    VoiceChannelInfo,
    VoiceMember,
)
from bot.core.ports.driven.countdown_repository import CountdownRepository
from bot.core.ports.driven.moderation_log import ModerationLog
from bot.core.ports.driven.session_bans import SessionBans
from bot.core.ports.driven.session_reader import SessionReader
from bot.core.ports.driven.session_repository import SessionRepository
from bot.core.ports.driving.queries.camera import CountdownCard
from bot.core.ports.driving.queries.session import BannedMember, SessionCard, SessionStatus

GUILD_ID = 1
OTHER_GUILD_ID = 2
CHANNEL_ID = 10  # the Lounge voice channel: everyone can see it, and the bot has every permission there
OTHER_CHANNEL_ID = 11  # another voice channel in GUILD
HIDDEN_CHANNEL_ID = 12  # a voice channel in GUILD that COHOST can't see
NO_PERMISSIONS_CHANNEL_ID = 13  # a voice channel where the bot lacks Move Members and Embed Links
TEXT_CHANNEL_ID = 20  # not a voice channel: a text channel, or one the bot can't see
ELSEWHERE_CHANNEL_ID = 30  # a voice channel in OTHER_GUILD

MODERATOR_ROLE_ID = 700  # an allowed role in GUILD
ELSEWHERE_ROLE_ID = 701  # an allowed role in OTHER_GUILD
PLAIN_ROLE_ID = 702  # a role in GUILD that isn't allowed
ALLOWED_ROLE_IDS = frozenset({MODERATOR_ROLE_ID, ELSEWHERE_ROLE_ID})

HOST_ID = 100  # has MODERATOR_ROLE in GUILD
COHOST_ID = 101  # has MODERATOR_ROLE in GUILD
MEMBER_ID = 200  # in GUILD, without an allowed role
OTHER_MEMBER_ID = 201  # in GUILD, without an allowed role
MUSIC_BOT_ID = 300  # a bot in GUILD, with MODERATOR_ROLE
ELSEWHERE_HOST_ID = 400  # has ELSEWHERE_ROLE in OTHER_GUILD, and is in GUILD without a role
STRANGER_ID = 999  # in no server the bot is in

START = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
GRACE = CAMERA_GRACE_PERIOD


class FakeClock:
    """The time the use cases see; tests move it forward."""

    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class FakeChatPlatform(ChatPlatform):
    """Discord as a few collections: the voice channels, the members and their roles, and who is connected where."""

    def __init__(self) -> None:
        self.channels: dict[int, VoiceChannelInfo] = {
            CHANNEL_ID: VoiceChannelInfo(CHANNEL_ID, GUILD_ID, "Lounge", missing_permissions=()),
            OTHER_CHANNEL_ID: VoiceChannelInfo(OTHER_CHANNEL_ID, GUILD_ID, "Study room", missing_permissions=()),
            HIDDEN_CHANNEL_ID: VoiceChannelInfo(HIDDEN_CHANNEL_ID, GUILD_ID, "Staff room", missing_permissions=()),
            NO_PERMISSIONS_CHANNEL_ID: VoiceChannelInfo(
                NO_PERMISSIONS_CHANNEL_ID, GUILD_ID, "Cinema", missing_permissions=("Embed Links", MOVE_MEMBERS)
            ),
            ELSEWHERE_CHANNEL_ID: VoiceChannelInfo(ELSEWHERE_CHANNEL_ID, OTHER_GUILD_ID, "Hangout", missing_permissions=()),
        }
        self.roles: dict[int, dict[int, set[int]]] = {  # server -> member -> their roles
            GUILD_ID: {
                HOST_ID: {MODERATOR_ROLE_ID},
                COHOST_ID: {MODERATOR_ROLE_ID, PLAIN_ROLE_ID},
                MEMBER_ID: {PLAIN_ROLE_ID},
                OTHER_MEMBER_ID: set(),
                MUSIC_BOT_ID: {MODERATOR_ROLE_ID},
                ELSEWHERE_HOST_ID: set(),
            },
            OTHER_GUILD_ID: {ELSEWHERE_HOST_ID: {ELSEWHERE_ROLE_ID}, MEMBER_ID: set()},
        }
        self.bots = {MUSIC_BOT_ID}
        self.hidden_from: dict[int, set[int]] = {HIDDEN_CHANNEL_ID: {COHOST_ID}}  # channel -> who can't see it
        self.voice: dict[int, dict[int, bool]] = {}  # voice channel -> member connected -> camera on
        self.forbidden: set[int] = set()  # channels where Discord refuses to disconnect anyone
        self.disconnections: list[tuple[int, int, DisconnectReason]] = []  # (channel, member, reason)

    # --- What a test does in Discord ---

    def join(self, user_id: int, channel_id: int = CHANNEL_ID, *, camera_on: bool = False) -> None:
        self.leave(user_id)
        self.voice.setdefault(channel_id, {})[user_id] = camera_on

    def leave(self, user_id: int) -> None:
        for members in self.voice.values():
            members.pop(user_id, None)

    def camera(self, user_id: int, on: bool) -> None:
        for members in self.voice.values():
            if user_id in members:
                members[user_id] = on

    def connected(self, channel_id: int = CHANNEL_ID) -> dict[int, bool]:
        return dict(self.voice.get(channel_id, {}))

    # --- The port ---

    async def get_voice_channel(self, channel_id):
        return self.channels.get(channel_id)

    async def member_access(self, *, guild_id, channel_id, user_id):
        roles = self.roles.get(guild_id, {}).get(user_id)
        if roles is None:
            return NO_ACCESS
        channel = self.channels.get(channel_id)
        return MemberAccess(
            is_member=True,
            is_bot=user_id in self.bots,
            can_view_channel=(
                channel is not None
                and channel.guild_id == guild_id
                and user_id not in self.hidden_from.get(channel_id, set())
            ),
            role_ids=frozenset(roles),
        )

    async def voice_members(self, channel_id):
        return [
            VoiceMember(user_id=user_id, is_bot=user_id in self.bots, camera_on=camera_on)
            for user_id, camera_on in self.voice.get(channel_id, {}).items()
        ]

    async def disconnect(self, *, channel_id, user_id, reason):
        if user_id not in self.voice.get(channel_id, {}):
            return Disconnection.NOT_CONNECTED
        if channel_id in self.forbidden:
            return Disconnection.FORBIDDEN
        del self.voice[channel_id][user_id]
        self.disconnections.append((channel_id, user_id, reason))
        return Disconnection.DONE


# --- The database, as lists, behind every storage port ------------------------------


@dataclass
class SessionRecord:
    session_id: int
    guild_id: int
    channel_id: int
    moderator_id: int
    started_by: int
    started_at: datetime
    ended_at: datetime | None = None
    ended_by: int | None = None


@dataclass
class CountdownRecord:
    countdown_id: int
    session_id: int
    user_id: int
    started_at: datetime
    deadline: datetime
    status: CountdownStatus


@dataclass
class BanRecord:
    session_id: int
    user_id: int
    banned_by: int
    banned_at: datetime
    lifted_by: int | None = None


class FakeStore:
    """The database: the write side's four ports and the read side's, over the same records."""

    def __init__(self, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock()
        self.session_records: list[SessionRecord] = []
        self.countdown_records: list[CountdownRecord] = []
        self.ban_records: list[BanRecord] = []
        self.actions: list[tuple[int, ModerationAction, int, int]] = []  # (session, action, actor, target)
        self.sessions = FakeSessions(self)
        self.countdowns = FakeCountdowns(self)
        self.bans = FakeBans(self)
        self.moderation_log = FakeModerationLog(self)
        self.reader = FakeReader(self)

    def session(self, session_id: int) -> SessionRecord | None:
        return next((record for record in self.session_records if record.session_id == session_id), None)

    def countdown(self, countdown_id: int) -> CountdownRecord | None:
        return next((record for record in self.countdown_records if record.countdown_id == countdown_id), None)

    def countdowns_of(self, user_id: int) -> list[CountdownRecord]:
        return [record for record in self.countdown_records if record.user_id == user_id]

    def running(self) -> dict[int, CountdownRecord]:
        """The running countdowns, by member."""
        return {r.user_id: r for r in self.countdown_records if r.status is CountdownStatus.RUNNING}


class FakeSessions(SessionRepository):
    def __init__(self, store: FakeStore) -> None:
        self._store = store

    async def add(self, session: NewSession) -> int | None:
        if any(r.channel_id == session.channel_id and r.ended_at is None for r in self._store.session_records):
            return None
        session_id = len(self._store.session_records) + 1
        self._store.session_records.append(
            SessionRecord(
                session_id=session_id,
                guild_id=session.guild_id,
                channel_id=session.channel_id,
                moderator_id=session.started_by,
                started_by=session.started_by,
                started_at=self._store.clock(),
            )
        )
        return session_id

    async def get(self, session_id):
        record = self._store.session(session_id)
        return _to_session(record) if record is not None else None

    async def active_in(self, channel_id):
        for record in self._store.session_records:
            if record.channel_id == channel_id and record.ended_at is None:
                return _to_session(record)
        return None

    async def all_active(self):
        return [_to_session(r) for r in self._store.session_records if r.ended_at is None]

    async def transfer(self, session_id, *, from_id, to_id):
        record = self._store.session(session_id)
        if record is None or record.ended_at is not None or record.moderator_id != from_id:
            return False
        record.moderator_id = to_id
        return True

    async def end(self, session_id, *, ended_by):
        record = self._store.session(session_id)
        if record is None or record.ended_at is not None:
            return False
        record.ended_at, record.ended_by = self._store.clock(), ended_by
        return True


def _to_session(record: SessionRecord) -> Session:
    return Session(
        session_id=record.session_id,
        guild_id=record.guild_id,
        channel_id=record.channel_id,
        moderator_id=record.moderator_id,
        started_by=record.started_by,
        is_active=record.ended_at is None,
    )


class FakeCountdowns(CountdownRepository):
    def __init__(self, store: FakeStore) -> None:
        self._store = store

    async def start(self, countdown: NewCountdown) -> int | None:
        assert self._store.session(countdown.session_id) is not None, "the database refuses an unknown session"
        assert countdown.deadline > countdown.started_at
        if await self.running_for(countdown.session_id, countdown.user_id) is not None:
            return None
        countdown_id = len(self._store.countdown_records) + 1
        self._store.countdown_records.append(
            CountdownRecord(
                countdown_id=countdown_id,
                session_id=countdown.session_id,
                user_id=countdown.user_id,
                started_at=countdown.started_at,
                deadline=countdown.deadline,
                status=CountdownStatus.RUNNING,
            )
        )
        return countdown_id

    async def get(self, countdown_id):
        record = self._store.countdown(countdown_id)
        return _to_countdown(record) if record is not None else None

    async def running_for(self, session_id, user_id):
        for record in self._store.countdown_records:
            if (record.session_id, record.user_id, record.status) == (session_id, user_id, CountdownStatus.RUNNING):
                return _to_countdown(record)
        return None

    async def running_in(self, session_id):
        return [
            _to_countdown(r)
            for r in self._store.countdown_records
            if r.session_id == session_id and r.status is CountdownStatus.RUNNING
        ]

    async def close(self, countdown_id, status):
        record = self._store.countdown(countdown_id)
        if record is None or record.status is not CountdownStatus.RUNNING:
            return False
        record.status = status
        return True

    async def close_running(self, session_id, status):
        for record in self._store.countdown_records:
            if record.session_id == session_id and record.status is CountdownStatus.RUNNING:
                record.status = status


def _to_countdown(record: CountdownRecord) -> Countdown:
    return Countdown(
        countdown_id=record.countdown_id,
        session_id=record.session_id,
        user_id=record.user_id,
        started_at=record.started_at,
        deadline=record.deadline,
        status=record.status,
    )


class FakeBans(SessionBans):
    def __init__(self, store: FakeStore) -> None:
        self._store = store

    def _in_force(self, session_id: int, user_id: int) -> BanRecord | None:
        for record in self._store.ban_records:
            if (record.session_id, record.user_id) == (session_id, user_id) and record.lifted_by is None:
                return record
        return None

    async def ban(self, *, session_id, user_id, banned_by):
        if self._in_force(session_id, user_id) is not None:
            return False
        self._store.ban_records.append(BanRecord(session_id, user_id, banned_by, banned_at=self._store.clock()))
        return True

    async def lift(self, *, session_id, user_id, lifted_by):
        record = self._in_force(session_id, user_id)
        if record is None:
            return False
        record.lifted_by = lifted_by
        return True

    async def is_banned(self, *, session_id, user_id):
        return self._in_force(session_id, user_id) is not None


class FakeModerationLog(ModerationLog):
    def __init__(self, store: FakeStore) -> None:
        self._store = store

    async def record(self, *, session_id, action, actor_id, target_id):
        self._store.actions.append((session_id, action, actor_id, target_id))


class FakeReader(SessionReader):
    def __init__(self, store: FakeStore) -> None:
        self._store = store

    def _card(self, record: SessionRecord) -> SessionCard:
        return SessionCard(
            session_id=record.session_id,
            guild_id=record.guild_id,
            channel_id=record.channel_id,
            moderator_id=record.moderator_id,
            started_by=record.started_by,
            started_at=record.started_at,
            ended_at=record.ended_at,
            ended_by=record.ended_by,
        )

    def _countdown_card(self, record: CountdownRecord) -> CountdownCard:
        session = self._store.session(record.session_id)
        assert session is not None
        return CountdownCard(
            countdown_id=record.countdown_id,
            session_id=record.session_id,
            guild_id=session.guild_id,
            channel_id=session.channel_id,
            user_id=record.user_id,
            started_at=record.started_at,
            deadline=record.deadline,
            status=record.status,
        )

    async def get_session(self, session_id):
        record = self._store.session(session_id)
        return self._card(record) if record is not None else None

    async def status_in(self, channel_id):
        record = next(
            (r for r in self._store.session_records if r.channel_id == channel_id and r.ended_at is None), None
        )
        if record is None:
            return None
        session_id = record.session_id
        return SessionStatus(
            session=self._card(record),
            countdowns=tuple(await self.running_countdowns(session_id)),
            banned=tuple(
                BannedMember(user_id=b.user_id, banned_by=b.banned_by, banned_at=b.banned_at)
                for b in self._store.ban_records
                if b.session_id == session_id and b.lifted_by is None
            ),
            kicks=sum(1 for s, action, _, _ in self._store.actions if s == session_id and action is ModerationAction.KICK),
            disconnects=sum(
                1
                for c in self._store.countdown_records
                if c.session_id == session_id and c.status is CountdownStatus.DISCONNECTED
            ),
        )

    async def get_countdown(self, countdown_id):
        record = self._store.countdown(countdown_id)
        return self._countdown_card(record) if record is not None else None

    async def running_countdowns(self, session_id=None):
        records = [
            r
            for r in self._store.countdown_records
            if r.status is CountdownStatus.RUNNING and (session_id is None or r.session_id == session_id)
        ]
        return [self._countdown_card(r) for r in sorted(records, key=lambda r: (r.deadline, r.countdown_id))]
