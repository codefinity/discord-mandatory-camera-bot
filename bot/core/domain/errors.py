"""Errors for requests the bot refuses because they break a business rule.

The Discord adapter turns each of these into a message for the member
(adapters/driving/discord/ui/messages.py, explain).
"""


class DomainError(Exception):
    """Base class for requests the bot refuses."""


class NotAVoiceChannel(DomainError):
    """The command was not used in a voice channel's chat, or the bot cannot see that voice channel."""


class CannotViewChannel(DomainError):
    """The member is not in the channel's server, or cannot see the voice channel."""


class MissingRole(DomainError):
    """The member has none of the roles allowed to use the bot (ALLOWED_ROLE_IDS)."""


class BotLacksPermissions(DomainError):
    """The bot lacks permissions it needs in the voice channel, such as Move Members to disconnect members."""

    def __init__(self, missing: tuple[str, ...]) -> None:
        super().__init__(missing)
        self.missing = missing
        """The permissions' names, as Discord shows them, such as "Move Members"."""


class SessionAlreadyRunning(DomainError):
    """The voice channel already has a camera session."""


class NoSession(DomainError):
    """The voice channel has no camera session running (or there is no session with that ID)."""


class NotTheModerator(DomainError):
    """Only the session's moderator may end it, kick, ban, unban, or hand moderation over."""


class CannotTargetYourself(DomainError):
    """The moderator named themselves: they cannot kick, ban, unban, or hand moderation to themselves."""


class NotInChannel(DomainError):
    """The member named is not connected to the session's voice channel."""


class TargetIsABot(DomainError):
    """A bot cannot be a session's moderator."""


class TargetLacksRole(DomainError):
    """The member named has none of the roles allowed to use the bot, so they cannot moderate a session."""


class AlreadyBanned(DomainError):
    """The member is already banned from the session."""


class NotBanned(DomainError):
    """The member is not banned from the session."""
