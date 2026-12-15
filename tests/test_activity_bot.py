"""Activity Bot handler / permission tests (Telegram and DB mocked)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

import pytest

import activity_bot.bot as bot


def _user(uid, is_bot=False):
    return SimpleNamespace(id=uid, is_bot=is_bot, username="u", first_name="U")


def _chat(cid):
    return SimpleNamespace(id=cid)


def _msg(text, uid, cid, is_bot=False):
    return SimpleNamespace(
        chat=_chat(cid), from_user=_user(uid, is_bot), text=text,
        reply_text=AsyncMock(),
    )


def _update(uid, cid, text=None, is_bot=False):
    msg = _msg(text, uid, cid, is_bot) if text is not None else _msg("", uid, cid, is_bot)
    return SimpleNamespace(
        effective_user=_user(uid, is_bot),
        effective_chat=_chat(cid),
        effective_message=msg,
    )


def _ctx(bot_status="member"):
    ctx = SimpleNamespace(
        args=[],
        user_data={},
        bot=SimpleNamespace(
            get_chat_member=AsyncMock(
                return_value=SimpleNamespace(status=bot_status)
            )
        ),
    )
    return ctx


def test_require_admin_by_configured_admin_id():
    # ADMIN_ID env is "123456789" in tests.
    update = _update(123456789, -1001234567890)
    out = asyncio.run(bot.require_admin(update, _ctx()))
    assert out is True


def test_require_admin_by_group_status():
    # Non-configured user, in the group, with admin status => True.
    update = _update(999, -1001234567890)
    out = asyncio.run(bot.require_admin(update, _ctx(bot_status="administrator")))
    assert out is True


def test_require_admin_rejected_for_member():
    update = _update(999, -1001234567890)
    out = asyncio.run(bot.require_admin(update, _ctx(bot_status="member")))
    assert out is False


def test_require_admin_configured_works_any_chat():
    # The configured ADMIN_ID is granted admin in private OR any group chat
    # (per the original behavior), so it must return True even in a different chat.
    update = _update(123456789, -999999)
    out = asyncio.run(bot.require_admin(update, _ctx(bot_status="member")))
    assert out is True


def test_require_admin_rejected_unknown_in_wrong_chat():
    # A non-configured user, not in the configured group, is never admin.
    update = _update(555, -42)
    out = asyncio.run(bot.require_admin(update, _ctx(bot_status="member")))
    assert out is False


def test_track_message_records_non_admin():
    with patch.object(bot, "record_activity") as rec:
        update = _update(555, -1001234567890, text="hello")
        asyncio.run(bot.track_message(update, _ctx(bot_status="member")))
        rec.assert_called_once()


def test_track_message_skips_admin():
    with patch.object(bot, "record_activity") as rec:
        update = _update(555, -1001234567890, text="hello")
        asyncio.run(bot.track_message(update, _ctx(bot_status="administrator")))
        rec.assert_not_called()


def test_track_message_skips_wrong_chat():
    with patch.object(bot, "record_activity") as rec:
        update = _update(555, -42, text="hello")
        asyncio.run(bot.track_message(update, _ctx(bot_status="member")))
        rec.assert_not_called()


def test_track_message_skips_bot_user():
    with patch.object(bot, "record_activity") as rec:
        update = _update(555, -1001234567890, text="hello", is_bot=True)
        asyncio.run(bot.track_message(update, _ctx(bot_status="member")))
        rec.assert_not_called()


def test_leaderboard_command_sends_url():
    update = _update(123, -1001234567890)
    asyncio.run(bot.leaderboard_command(update, _ctx()))
    update.effective_message.reply_text.assert_awaited_once()
    text = update.effective_message.reply_text.call_args.args[0]
    assert "https://" in text


def test_build_application_with_token():
    # TOKEN is set in conftest; build_application must succeed and register handlers.
    application = bot.build_application()
    total = sum(len(g) for g in application.handlers.values())
    # 1 message handler (tracking) + 9 command handlers + 1 callback handler
    assert total == 11


def test_init_database_handles_missing_table():
    # If the table is missing, init_database must raise a clear RuntimeError
    # rather than fail silently.
    class FakeCur:
        def execute(self, *a, **k):
            raise RuntimeError("table missing simulation")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeConn:
        def cursor(self, *a, **k):
            return FakeCur()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    with patch("activity_bot.bot.psycopg2.connect", return_value=FakeConn()), \
         pytest.raises(RuntimeError):
        bot.init_database()
