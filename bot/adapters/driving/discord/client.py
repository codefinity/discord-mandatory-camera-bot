"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import asyncio
import logging

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.commands import camera_group
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.timer import CountdownTimers
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.adapters.driving.discord.voice import resume_sessions, track_voice_state

log = logging.getLogger(__name__)


class CameraClient(discord.Client):
    def __init__(self, *, allowed_role_ids: frozenset[int]) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # Who is in each voice channel, and whether their camera is on.
        intents.voice_states = True
        # Privileged (turned on in the Developer Portal): every member's roles,
        # to check who may use the bot and what they can see.
        intents.members = True
        # The bot posts in a voice channel's chat but never joins its audio,
        # so it needs no voice libraries (PyNaCl, davey). Without this,
        # discord.py warns at every start that "voice will NOT be supported".
        discord.VoiceClient.warn_nacl = False
        discord.VoiceClient.warn_dave = False
        super().__init__(intents=intents)
        # The roles whose members may use /camera; only for the start-up log.
        self.allowed_role_ids = allowed_role_ids
        self.tree = app_commands.CommandTree(self)
        self.tree.add_command(camera_group)
        self.tree.error(self._on_app_command_error)
        # The visual timers of the running countdowns.
        self.timers = CountdownTimers(self)
        # The changes that start or end countdowns run one at a time: voice
        # updates, /camera start and stop, and catching up after a
        # reconnection. Two updates of one member (camera off, then on) must
        # not overtake each other. Kicks, bans and deadlines don't wait for
        # it: they ask Discord to disconnect someone, which may be slow, and
        # their outcome doesn't depend on the order.
        self.state_lock = asyncio.Lock()
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Register /camera with Discord. It replaces the bot's global commands
        # with the ones in the tree, so it is safe to run on every start.
        await self.tree.sync()

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        check_roles(self)
        try:
            await resume_sessions(self)
        except Exception:
            log.exception("Catching up with the camera sessions failed")

    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        try:
            await track_voice_state(self, member, before, after)
        except Exception:
            log.exception("Handling a voice update of member %s failed", member.id)

    async def close(self) -> None:
        self.timers.stop()
        await super().close()

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)


def check_roles(client: CameraClient) -> None:
    """Log, for each server, which of ALLOWED_ROLE_IDS are its roles: their members may use /camera."""
    allowed = client.allowed_role_ids
    found: set[int] = set()
    for guild in client.guilds:
        roles = [role for role in guild.roles if role.id in allowed]
        found.update(role.id for role in roles)
        if roles:
            log.info(
                "In %r, members with %s can use /camera", guild.name, ", ".join(repr(role.name) for role in roles)
            )
        else:
            log.warning("In %r, no one can use /camera: none of ALLOWED_ROLE_IDS is one of its roles", guild.name)
    for role_id in sorted(allowed - found):
        log.warning("Role %s in ALLOWED_ROLE_IDS is not a role of any server the bot is in", role_id)
