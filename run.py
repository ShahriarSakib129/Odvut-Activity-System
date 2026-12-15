"""Odvut-Activity-System — single-service orchestrator.

This is the entry point Render (or any host) runs. It launches:

  1. The Flask website via Gunicorn (production WSGI), bound to 0.0.0.0:$PORT.
  2. The Activity Telegram bot (long-polling) in a managed worker thread.
  3. The Guard Telegram bot (long-polling) in a managed worker thread.

All three share one process / one Render Web Service. The website owns the only
listening port; the bots run headless (no port) and poll Telegram. A single
stop signal drives graceful shutdown of the bots; SIGTERM/SIGINT are forwarded
to Gunicorn and then to the bots.

Design notes
------------
* Each bot runs in its own thread with its own asyncio event loop. This is
  required because python-telegram-bot's ``run_polling`` owns an event loop, and
  we have two independent bots plus a WSGI server in one process.
* ``run_bot_in_thread`` guarantees an Application is started at most once, so we
  never accidentally run duplicate pollers for the same bot.
* If a required environment variable is missing, the affected component is
  skipped and an error is recorded. We exit non-zero if any REQUIRED component
  failed, so Render restarts the deployment instead of serving a silently broken
  service.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Make sure the repo root (where activity_web/, activity_bot/, guard_bot/ and
# shared/ live) is always importable, regardless of the host's working dir.
for _p in (str(ROOT),):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_runner():
    """Import shared.runner, with a direct file-path fallback.

    This guarantees the orchestrator can load the bot runner even if the
    'shared' package is not on sys.path for some reason (e.g. an unusual
    working directory on the host). It also emits a clear, actionable error
    if shared/runner.py is genuinely missing from the deployment.
    """
    try:
        from shared.runner import (  # noqa: F401
            run_bot_in_thread,
            STOP_EVENT,
            request_stop,
        )
        return run_bot_in_thread, STOP_EVENT, request_stop
    except Exception as exc:  # pragma: no cover - defensive
        logging.getLogger("odvut-runner").warning(
            "Normal import of shared.runner failed (%s); using file-path fallback.", exc
        )
        runner_path = ROOT / "shared" / "runner.py"
        if not runner_path.exists():
            raise RuntimeError(
                f"shared/runner.py not found at {runner_path}. "
                f"cwd={os.getcwd()} sys.path={sys.path}. "
                "Ensure the 'shared' directory was committed/pushed."
            )
        spec = importlib.util.spec_from_file_location("shared_runner_fallback", runner_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.run_bot_in_thread, module.STOP_EVENT, module.request_stop


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
)
logger = logging.getLogger("odvut-runner")

run_bot_in_thread, STOP_EVENT, request_stop = _load_runner()

import activity_bot.bot as activity_bot  # noqa: E402
import guard_bot.bot as guard_bot  # noqa: E402

GUNICORN_PROC: subprocess.Popen | None = None
COMPONENT_ERRORS: list[str] = []


def _start_web() -> subprocess.Popen:
    """Launch the Flask website with Gunicorn as a managed subprocess."""
    global GUNICORN_PROC
    port = os.getenv("PORT", "10000")
    cmd = [
        sys.executable, "-m", "gunicorn",
        "--bind", f"0.0.0.0:{port}",
        "--workers", "1",
        "--timeout", "120",
        "--access-logfile", "-",
        "--error-logfile", "-",
        "activity_web.app:app",
    ]
    logger.info("Starting web (Gunicorn) on 0.0.0.0:%s", port)
    GUNICORN_PROC = subprocess.Popen(cmd, cwd=str(ROOT))
    return GUNICORN_PROC


def _start_activity_bot() -> None:
    token = os.getenv("ACTIVITY_BOT_TOKEN")
    if not token:
        logger.error("ACTIVITY_BOT_TOKEN missing — Activity Bot will NOT start.")
        COMPONENT_ERRORS.append("ACTIVITY_BOT_TOKEN")
        return
    try:
        activity_bot.configured_group_id()  # validates GROUP_ID
        activity_bot.init_database()        # safe, idempotent migration only
    except Exception:
        logger.exception("Activity Bot configuration/database init failed")
        COMPONENT_ERRORS.append("activity-bot")
        return
    try:
        application = activity_bot.build_application()
        run_bot_in_thread(application, "activity-bot", STOP_EVENT)
        logger.info("Activity Bot started.")
    except Exception:
        logger.exception("Failed to start Activity Bot")
        COMPONENT_ERRORS.append("activity-bot")


def _start_guard_bot() -> None:
    token = os.getenv("GUARD_BOT_TOKEN")
    if not token:
        logger.error("GUARD_BOT_TOKEN missing — Guard Bot will NOT start.")
        COMPONENT_ERRORS.append("GUARD_BOT_TOKEN")
        return
    # Guard against a user accidentally reusing the same token for both bots;
    # two pollers on one token compete for the same updates.
    activity_token = os.getenv("ACTIVITY_BOT_TOKEN")
    if activity_token and activity_token == token:
        logger.critical(
            "GUARD_BOT_TOKEN is identical to ACTIVITY_BOT_TOKEN. "
            "The Guard Bot and Activity Bot must use DIFFERENT bot tokens."
        )
        COMPONENT_ERRORS.append("guard-bot-token-clash")
        return
    try:
        application = guard_bot.build_application()
        run_bot_in_thread(application, "guard-bot", STOP_EVENT)
        logger.info("Guard Bot started.")
    except Exception:
        logger.exception("Failed to start Guard Bot")
        COMPONENT_ERRORS.append("guard-bot")


def _shutdown(signum, frame) -> None:
    logger.info("Received signal %s — shutting down.", signum)
    # 1) Stop the bots gracefully (they poll STOP_EVENT).
    request_stop()
    # 2) Ask Gunicorn to stop. Give it a grace period, then hard-kill.
    if GUNICORN_PROC is not None and GUNICORN_PROC.poll() is None:
        try:
            GUNICORN_PROC.terminate()
        except Exception:
            pass
        for _ in range(50):  # up to ~5s
            if GUNICORN_PROC.poll() is not None:
                break
            time.sleep(0.1)
        if GUNICORN_PROC.poll() is None:
            try:
                GUNICORN_PROC.kill()
            except Exception:
                pass


def main() -> int:
    # ----- Background workers (bots) -----
    _start_activity_bot()
    _start_guard_bot()

    # ----- Web server (owns the only port) -----
    if not os.getenv("DATABASE_URL"):
        logger.error("DATABASE_URL missing — website leaderboard will NOT work.")
        COMPONENT_ERRORS.append("DATABASE_URL")
    web_proc = _start_web()

    # ----- Signal handling -----
    try:
        signal.signal(signal.SIGTERM, _shutdown)
        signal.signal(signal.SIGINT, _shutdown)
    except ValueError:
        # Not in main thread? ignore (shouldn't happen here).
        pass

    # ----- Monitor -----
    # Wait for Gunicorn. If it exits (crash / deploy stop), propagate the exit
    # code so Render notices and restarts the whole service.
    try:
        rc = web_proc.wait()
    except KeyboardInterrupt:
        _shutdown(signal.SIGINT, None)
        rc = 0

    logger.info("Web process exited with code %s.", rc)

    # Make sure bots are asked to stop on the way out.
    request_stop()
    # Brief grace for bot threads to unwind (they are daemons regardless).
    time.sleep(1.0)

    # Decide exit code: a crashed web server or any missing-required-component
    # failure is a hard error; otherwise report success.
    if rc != 0 or COMPONENT_ERRORS:
        logger.error("Service exiting with errors: %s", COMPONENT_ERRORS or f"web rc={rc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
