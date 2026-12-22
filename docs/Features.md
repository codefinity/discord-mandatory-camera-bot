# Features of the bot

## The request

1. When the bot is initiated, all the users are required to turn on their cameras.
2. When a user is already present or a new user joins, they are given 30 seconds to turn on their cameras.
3. The 30 seconds must be shown as a visual timer to the user.
4. If the users do not turn on their cameras in 30 seconds, they are kicked from the channel.
5. If a user turns off their camera while the session is going on, the 30-second timer is shown again. If they do not turn on their camera in 30 seconds, they are kicked from the channel.
6. Only people with particular roles are able to use this bot.
7. The initiator is able to kick or ban users.
8. The initiator is able to transfer the moderatorship to a user in the channel.

Architecture: as in `discord-spark-conversation`, with CQRS: SQLAlchemy for the write side, plain SQL for the read side.

## How each feature is built

### 1. Initiating the bot: a camera session

- A member types **`/camera start`** in a **voice channel's chat** (Discord's "text in voice": the speech-bubble icon next to the channel's name). This starts a **camera session** in that voice channel. The member who started it is its **moderator**.
- The bot posts a public card: "Cameras on, please", the channel, the rule, and the moderator.
- A voice channel has at most one session at a time. A second `/camera start` there is refused, and says to look at `/camera status`.
- The bot refuses to start a session where it couldn't enforce it. It needs **View Channels**, **Send Messages** and **Embed Links** in the voice channel to show the timers, and **Move Members** to disconnect members. The refusal names the missing permissions.
- `/camera` anywhere else (a text channel, a stage channel) is refused, with a message only the member sees, saying where to use it.

### 2, 4 and 5. Thirty seconds to turn the camera on

- During a session, every member connected to the voice channel must have their **camera** on. Each member whose camera is off has a **countdown** of 30 seconds:
  - everyone in the channel with their camera off when the session starts;
  - anyone who joins with their camera off;
  - anyone who turns their camera off during the session.
- A member who turns their camera on in time stays, and their countdown stops. A member who leaves in time is left alone.
- **At the deadline**, the bot looks at Discord again: if the member is still connected and their camera is still off, it **disconnects them from the voice channel** ("kicked from the channel"). They can join again, and then get another 30 seconds.
- The deadline is stored with the countdown, so it survives a restart of the bot. Muting, deafening or screen sharing doesn't change it. A member who turns their camera on and then off again, or leaves and joins again, gets a new 30 seconds.
- **Bots are exempt**: they have no camera. **Screen sharing** (Go Live) is not a camera.
- The session **ends** when its moderator types `/camera stop`, or by itself when no one but bots is left in the channel. Its running countdowns stop.

### 3. The visual timer

Each countdown has a **timer card** in the voice channel's chat:

- The message mentions the member ("@Sam, turn your camera on within 30 seconds."), so Discord notifies them and only them.
- The card shows ten squares that go out one by one as the time runs out, green, then yellow, then red; the seconds left; and Discord's own live countdown ("I'll disconnect you in 25 seconds"), which every member's Discord app counts down each second.
- The bot redraws the squares every 5 seconds. Discord limits how often a bot may edit messages, so the live countdown carries the seconds in between. A slow redraw never delays the deadline.
- When the countdown ends, the card says how: "Camera on" (green, removed after 15 seconds), "Time's up: … was disconnected" (red, kept for the moderator to see), "No longer in the channel" or "Session ended" (removed after 15 seconds).
- If the bot can't post the card, the deadline still holds: the card is a courtesy, the rule is in the core.

### 6. Only particular roles

- The roles are listed in `.env` (`ALLOWED_ROLE_IDS`), by ID. They may be roles of several servers.
- Only members with one of them can use `/camera`: start a session, moderate it, and see `/camera status`. Anyone else is told so, privately.
- The moderator must keep their role: a moderator whose role was taken away can no longer moderate.
- Members without a role are still bound by the session: they must turn their camera on.

### 7. Kick and ban

- **`/camera kick member`**: the moderator disconnects a member from the voice channel. They may join again (with 30 seconds to turn their camera on).
- **`/camera ban member`**: the moderator bans a member **from the session**. The bot disconnects them now, if they are connected, and again whenever they join, until the session ends or the moderator types **`/camera unban member`**. A member can be banned before they join.
- The answers go only to the moderator. Each kick, ban and unban is kept in the session's moderation log.

### 8. Handing moderation over

- **`/camera transfer member`**: the moderator makes another member the moderator. The new moderator must be **connected to the voice channel** ("a user in the channel"), must not be a bot, and must have one of the bot's roles (only they may use the bot).
- The bot posts a public card naming the new moderator, and notifies them. The old moderator becomes an ordinary member of the session.
- If two transfers happen at once, the first counts.

### /camera status

Anyone with one of the bot's roles can see, privately: the moderator and who started the session, who has their camera off and when they will be disconnected, who is banned, and how many members were disconnected or kicked so far.

## Choices made without asking (please confirm)

These were not settled by the request. Each has a sensible default; say if you want another.

- **"Initiating the bot" is a command**, `/camera start`, in a voice channel's chat, and the session is for that voice channel. Alternative: a command in any text channel for the voice channel the member is in.
- **The command names**: one command, `/camera`, with `start`, `stop`, `status`, `kick`, `ban`, `unban` and `transfer`.
- **"Kicked from the channel" means disconnected from the voice channel**, not kicked from the server. The member can join again, and gets 30 seconds again.
- **A ban is a ban from the session**: the bot disconnects the member whenever they join, until the session ends or the moderator unbans them. It is not a server ban: a moderator of a camera session shouldn't be able to ban members from the whole server through the bot. Alternative: a server ban (the bot would need Ban Members), or a ban that outlasts the session.
- **The rule applies to the moderator too**, when they are in the call: "all the users are required to turn on their cameras". Alternative: exempt the moderator.
- **The moderator need not be in the call** to start or moderate a session.
- **Bots are exempt**, and **screen sharing doesn't count** as a camera.
- **The timer card is public**, in the voice channel's chat, and mentions the member. Discord doesn't let a bot send a private (ephemeral) message to someone who hasn't used one of its commands. Alternative: a direct message (members may have them turned off).
- **The session ends when everyone has left**, so the next people to use the channel don't find cameras mandatory with no moderator there.
- **Only the moderator ends a session.** Members with an allowed role can't end someone else's, and neither can server admins without one of the roles.
- **The new moderator must have one of the bot's roles**, because only those members may use the bot.
- **Members with Administrator are not exempt and not moderators by default**: only the roles listed count.
- **After a restart**, the bot catches up with each session: countdowns keep their deadlines, and a member whose deadline passed while the bot was away is disconnected straight away if their camera is still off.
- **Kick, ban, unban and status answer privately**; start, stop and transfer post for everyone.

## Open questions

- Should some roles (such as admins, or presenters) be exempt from the camera rule?
- Should a server admin be able to end, or take over, a session whose moderator has left?
- Should the 30 seconds be a setting?
- Should bans outlast the session, for example for the rest of the day?
