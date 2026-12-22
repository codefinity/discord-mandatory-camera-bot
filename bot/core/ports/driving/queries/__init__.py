"""Queries: driving ports for the use cases that only read.

A query never changes anything. It reads through the read side (plain SQL,
SessionReader) or asks Discord (ChatPlatform), and returns read models: frozen
dataclasses defined here, never domain entities.
"""
