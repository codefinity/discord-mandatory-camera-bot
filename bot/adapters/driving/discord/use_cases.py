"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.camera import (
    ExpireCountdownUseCase,
    SyncSessionsUseCase,
    TrackVoiceStateUseCase,
)
from bot.core.ports.driving.commands.moderation import BanMemberUseCase, KickMemberUseCase, UnbanMemberUseCase
from bot.core.ports.driving.commands.session import (
    EndSessionUseCase,
    StartSessionUseCase,
    TransferModerationUseCase,
)
from bot.core.ports.driving.queries.camera import GetCountdownUseCase, ListRunningCountdownsUseCase
from bot.core.ports.driving.queries.session import GetSessionStatusUseCase, GetSessionUseCase


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    start_session: StartSessionUseCase  # /camera start
    end_session: EndSessionUseCase  # /camera stop
    transfer_moderation: TransferModerationUseCase  # /camera transfer
    kick_member: KickMemberUseCase  # /camera kick
    ban_member: BanMemberUseCase  # /camera ban
    unban_member: UnbanMemberUseCase  # /camera unban
    track_voice_state: TrackVoiceStateUseCase  # Discord's voice updates
    expire_countdown: ExpireCountdownUseCase  # a timer reaching its deadline
    sync_sessions: SyncSessionsUseCase  # after the bot (re)connects

    # --- Queries ---
    get_session: GetSessionUseCase  # the session cards
    get_session_status: GetSessionStatusUseCase  # /camera status
    get_countdown: GetCountdownUseCase  # what a timer card shows
    list_running_countdowns: ListRunningCountdownsUseCase  # the timers to show
