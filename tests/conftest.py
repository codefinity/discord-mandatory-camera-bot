import pytest

from main import build_use_cases
from tests.fakes import ALLOWED_ROLE_IDS, GRACE, FakeChatPlatform, FakeClock, FakeStore


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def platform() -> FakeChatPlatform:
    return FakeChatPlatform()


@pytest.fixture
def store(clock) -> FakeStore:
    return FakeStore(clock)


@pytest.fixture
def use_cases(platform, store, clock):
    """The real use cases, wired as main.py wires them, over the fakes, with the test's clock."""
    return build_use_cases(
        platform=platform,
        sessions=store.sessions,
        countdowns=store.countdowns,
        bans=store.bans,
        moderation_log=store.moderation_log,
        reader=store.reader,
        allowed_role_ids=ALLOWED_ROLE_IDS,
        now=clock,
        grace=GRACE,
    )
