"""Runner tests: confirm bots run in managed threads and duplicate polling is
prevented. The fake Application avoids any real Telegram connection."""
import asyncio
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from shared import runner


def _fake_application():
    updater = SimpleNamespace(
        start_polling=AsyncMock(),
        stop=AsyncMock(),
    )
    app = SimpleNamespace(
        initialize=AsyncMock(),
        start=AsyncMock(),
        stop=AsyncMock(),
        shutdown=AsyncMock(),
        updater=updater,
    )
    return app


def test_run_bot_in_thread_starts_and_stops():
    app = _fake_application()
    stop = threading.Event()
    t = runner.run_bot_in_thread(app, "fake-1", stop)
    assert t.is_alive()
    # Give the loop a moment to start polling.
    time.sleep(0.3)
    stop.set()
    t.join(timeout=5)
    assert not t.is_alive()


def test_run_bot_in_thread_prevents_duplicate():
    app = _fake_application()
    stop = threading.Event()
    t = runner.run_bot_in_thread(app, "fake-2", stop)
    assert t.is_alive()
    try:
        with pytest.raises(RuntimeError):
            runner.run_bot_in_thread(app, "fake-2", stop)
    finally:
        stop.set()
        t.join(timeout=5)
