"""Commands: driving ports for the use cases that change something.

A command changes the database through the write side (SQLAlchemy), and may
act in Discord through ChatPlatform (disconnecting a member). It returns at
most what the caller needs to reply: StartSession the session's ID,
TrackVoiceState the ID of a countdown it started. The caller then asks a query
for anything it has to display.
"""
