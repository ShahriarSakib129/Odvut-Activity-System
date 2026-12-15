"""Import / syntax / structure tests — confirm every module loads and the
expected routes and command handlers are present."""
from pathlib import Path
import importlib

ROOT = Path(__file__).resolve().parent.parent


def test_project_imports():
    # All modules must import without error under the test env.
    for mod in ["activity_web.app", "activity_bot.bot", "guard_bot.bot",
                "shared.runner", "run"]:
        importlib.import_module(mod)


def test_web_routes_present():
    from activity_web.app import app
    rules = {r.rule for r in app.url_map.iter_rules()}
    for expected in ["/", "/health", "/api/leaderboard", "/api/me",
                     "/api/card-media", "/avatar/<int:user_id>",
                     "/avatar-fallback.svg"]:
        assert expected in rules, f"missing route {expected}"


def test_activity_bot_handlers_present():
    import activity_bot.bot as bot
    application = bot.build_application()
    handlers = application.handlers
    # Flatten command handlers
    commands = set()
    for group in handlers.values():
        for h in group:
            for cmd in getattr(h, "commands", []) or []:
                commands.add(cmd)
    for expected in ["myrank", "top", "stats", "stat", "export",
                     "backup", "resetstats", "leaderboard", "id"]:
        assert expected in commands, f"missing command /{expected}"


def test_guard_bot_handler_present():
    import guard_bot.bot as bot
    application = bot.build_application()
    # One MessageHandler covering all messages.
    total = sum(len(g) for g in application.handlers.values())
    assert total >= 1


def test_runner_duplicate_guard_logic_exists():
    from shared.runner import run_bot_in_thread
    assert callable(run_bot_in_thread)
