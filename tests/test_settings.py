"""Reading the settings from .env, or from a profile's file such as .env.dev."""

from pathlib import Path

import pytest

from main import load_settings, main, parse_ids

REAL = "DISCORD_TOKEN=real-token\nALLOWED_ROLE_IDS=1, 2\n"
TEST = "DISCORD_TOKEN=test-token\nALLOWED_ROLE_IDS=3\n"


def write(directory, name, text):
    (directory / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123", {123}),
        ("123,456", {123, 456}),
        (" 123 , 456 ", {123, 456}),
        ("123,456,", {123, 456}),  # a trailing comma is fine
        ("123,123", {123}),
    ],
)
def test_parses_ids(raw, expected):
    assert parse_ids(raw) == frozenset(expected)


@pytest.mark.parametrize("raw", ["", "  ", ",", "abc", "123,abc", "123;456", "-5", "12.5", '"123"', "@moderators"])
def test_refuses_anything_but_ids(raw):
    with pytest.raises(ValueError):
        parse_ids(raw)


def test_reads_the_env_file(tmp_path):
    write(tmp_path, ".env", REAL + "DATABASE_PATH=/data/camera.db\n")

    settings = load_settings(environ={}, directory=tmp_path)

    assert (settings.token, settings.allowed_role_ids, settings.database_path) == (
        "real-token",
        {1, 2},
        Path("/data/camera.db"),
    )


def test_the_database_defaults_to_bot_db(tmp_path):
    write(tmp_path, ".env", REAL)

    assert load_settings(environ={}, directory=tmp_path).database_path == Path("bot.db")


def test_environment_variables_win_over_the_file(tmp_path):
    write(tmp_path, ".env", REAL)

    settings = load_settings(environ={"ALLOWED_ROLE_IDS": "9"}, directory=tmp_path)

    assert settings.allowed_role_ids == {9}


def test_the_settings_can_all_come_from_the_environment(tmp_path):
    settings = load_settings(environ={"DISCORD_TOKEN": "t", "ALLOWED_ROLE_IDS": "5"}, directory=tmp_path)

    assert (settings.token, settings.allowed_role_ids) == ("t", {5})


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("ALLOWED_ROLE_IDS=1\n", "DISCORD_TOKEN is not set"),
        ("DISCORD_TOKEN=  \nALLOWED_ROLE_IDS=1\n", "DISCORD_TOKEN is not set"),
        ("DISCORD_TOKEN=t\n", "ALLOWED_ROLE_IDS must list"),
        ("DISCORD_TOKEN=t\nALLOWED_ROLE_IDS=moderators\n", "ALLOWED_ROLE_IDS must list"),
    ],
)
def test_refuses_settings_that_are_missing_or_wrong(tmp_path, text, message):
    write(tmp_path, ".env", text)

    with pytest.raises(SystemExit, match=message):
        load_settings(environ={}, directory=tmp_path)


# --- Profiles -----------------------------------------------------------------------


def test_a_profile_reads_its_own_file_and_its_own_database(tmp_path):
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", TEST)

    settings = load_settings("dev", environ={}, directory=tmp_path)

    assert (settings.token, settings.allowed_role_ids, settings.database_path) == ("test-token", {3}, Path("bot-dev.db"))


def test_a_profile_never_reads_env(tmp_path):
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", "DISCORD_TOKEN=test-token\n")

    with pytest.raises(SystemExit, match="ALLOWED_ROLE_IDS"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_profile_needs_its_file(tmp_path):
    write(tmp_path, ".env", REAL)

    with pytest.raises(SystemExit, match=r"no \.env\.dev file"):
        load_settings("dev", environ={}, directory=tmp_path)


@pytest.mark.parametrize("profile", ["Dev", "../dev", "dev.local", ""])
def test_refuses_odd_profile_names(tmp_path, profile):
    with pytest.raises(SystemExit, match="not a profile name"):
        load_settings(profile, environ={}, directory=tmp_path)


@pytest.mark.parametrize("database", ["bot.db", "./bot.db"])
def test_a_profile_may_not_share_the_real_database(tmp_path, database, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", TEST + f"DATABASE_PATH={database}\n")

    with pytest.raises(SystemExit, match="same database as .env"):
        load_settings("dev", environ={}, directory=tmp_path)


def test_a_profile_may_share_the_token_and_roles(tmp_path):
    write(tmp_path, ".env", REAL)
    write(tmp_path, ".env.dev", REAL)

    assert load_settings("dev", environ={}, directory=tmp_path).database_path == Path("bot-dev.db")


def test_main_stops_with_the_settings_message(tmp_path, monkeypatch):
    monkeypatch.setattr("main.PROJECT_DIR", tmp_path)
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)

    with pytest.raises(SystemExit, match="DISCORD_TOKEN is not set"):
        main([])
