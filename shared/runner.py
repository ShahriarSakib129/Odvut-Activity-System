"""Shared helpers for running Telegram bots as managed background workers.

These utilities let the unified ``run.py`` launch both python-telegram-bot
Applications inside the same process (alongside the Flask/Gunicorn web server)
without:

* binding a port (the bots never run a web server — the website does),
* blocking the main thread (each bot runs in its own worker thread + event loop),
* duplicate polling (each Application is started exactly once and guarded),
* leaking resources on shutdown (the stop event drives a clean teardown).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Optional

logger = logging.getLogger("odvut.runner")

# A single process-wide stop signal. When set, every running bot worker exits
# its polling loop and shuts the Application down gracefully.
STOP_EVENT = threading.Event()

# Guards against accidentally starting the same Application twice (duplicate
# polling would make Telegram deliver each update to two instances).
_STARTED_APPS: set[int] = set()
_STARTED_LOCK = threading.Lock()


async def _run_application(application, stop_event: threading.Event) -> None:
    """Initialize, start polling, and idle until ``stop_event`` is set."""
    # ``drop_pending_updates`` is intentionally False to match original behavior.
    await application.initialize()
    await application.start()
    await application.updater.start_polling()

    # Idle on this thread's event loop until shutdown is requested.
    while not stop_event.is_set():
        await asyncio.sleep(0.5)

    # Graceful teardown.
    try:
        await application.updater.stop()
    finally:
        await application.stop()
        await application.shutdown()


def run_bot_in_thread(application, name: str, stop_event: Optional[threading.Event] = None):
    """Start ``application`` polling in a dedicated daemon thread.

    Returns the started :class:`threading.Thread`. Each application may only be
    started once per process; a second call raises ``RuntimeError``.
    """
    if stop_event is None:
        stop_event = STOP_EVENT

    app_id = id(application)
    with _STARTED_LOCK:
        if app_id in _STARTED_APPS:
            raise RuntimeError(f"Bot Application {name!r} is already running (duplicate polling prevented).")
        _STARTED_APPS.add(app_id)

    def _target() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(_run_application(application, stop_event))
        except Exception:
            logger.exception("Bot %r stopped with an error", name)
        finally:
            try:
                if not loop.is_closed():
                    loop.close()
            except Exception:
                pass
            with _STARTED_LOCK:
                _STARTED_APPS.discard(app_id)

    thread = threading.Thread(target=_target, name=f"bot-{name}", daemon=True)
    thread.start()
    logger.info("Started bot worker thread: %s", name)
    return thread


def request_stop() -> None:
    """Signal all running bot workers to shut down."""
    STOP_EVENT.set()
