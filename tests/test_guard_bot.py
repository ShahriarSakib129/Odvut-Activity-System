"""Guard Bot tests (Telegram mocked)."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

import guard_bot.bot as bot


def _msg(text, entities=None, caption=None):
    return SimpleNamespace(
        text=text,
        caption=caption,
        entities=entities or [],
        caption_entities=[],
        delete=AsyncMock(),
    )


def _update(text, entities=None):
    msg = _msg(text, entities)
    return SimpleNamespace(
        effective_chat=SimpleNamespace(id=-100),
        effective_user=SimpleNamespace(id=1, full_name="X"),
        message=msg,
    )


def test_link_pattern_matches_urls():
    assert bot.LINK_PATTERN.search("see https://example.com now")
    assert bot.LINK_PATTERN.search("visit www.example.com/path")
    assert bot.LINK_PATTERN.search("join t.me/channel")
    assert bot.LINK_PATTERN.search("http://a.b/c")


def test_link_pattern_ignores_plain_text():
    assert bot.LINK_PATTERN.search("just a normal sentence without links") is None


async def _run_delete(text, admin, entities=None):
    update = _update(text, entities)
    with patch.object(bot, "is_admin", AsyncMock(return_value=admin)):
        ctx = SimpleNamespace(
            bot=SimpleNamespace(get_chat_member=AsyncMock())
        )
        await bot.delete_link(update, ctx)
    return update.message.delete


def test_delete_link_removes_url_for_non_admin():
    delete = asyncio.run(_run_delete("check https://spam.com", admin=False))
    delete.assert_awaited_once()


def test_delete_link_removes_tme_for_non_admin():
    delete = asyncio.run(_run_delete("join t.me/scam", admin=False))
    delete.assert_awaited_once()


def test_delete_link_skips_admin():
    delete = asyncio.run(_run_delete("https://spam.com", admin=True))
    delete.assert_not_awaited()


def test_delete_link_skips_plain_text():
    delete = asyncio.run(_run_delete("hello friends how are you", admin=False))
    delete.assert_not_awaited()


def test_delete_link_uses_telegram_entities():
    # A TEXT_LINK entity should trigger deletion even if text has no raw URL.
    entities = [SimpleNamespace(type="text_link")]
    delete = asyncio.run(_run_delete("click here", admin=False, entities=entities))
    delete.assert_awaited_once()


def test_build_application_with_token():
    application = bot.build_application()
    total = sum(len(g) for g in application.handlers.values())
    assert total == 1
