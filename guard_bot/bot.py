import os
import re
import logging

from telegram import Update, MessageEntity
from telegram.ext import Application, MessageHandler, ContextTypes, filters


# =========================
# Logging
# =========================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)


# =========================
# Bot Token
# The Guard Bot uses its OWN token (GUARD_BOT_TOKEN), distinct from the
# Activity Bot / website token (ACTIVITY_BOT_TOKEN).
# =========================

TOKEN = os.getenv("GUARD_BOT_TOKEN")


# =========================
# Link Detection
# =========================

LINK_PATTERN = re.compile(
    r"("
    r"https?://[^\s]+|"
    r"www\.[^\s]+|"
    r"t\.me/[^\\s]+|"
    r"[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:/[^\\s]*)?"
    r")",
    re.IGNORECASE
)


# =========================
# Admin Check
# =========================

async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):

    try:

        member = await context.bot.get_chat_member(
            update.effective_chat.id,
            update.effective_user.id
        )

        return member.status in [
            "creator",
            "administrator"
        ]

    except Exception as e:

        logger.error(f"Admin check error: {e}")

        return False


# =========================
# Delete Link
# =========================

async def delete_link(update: Update, context: ContextTypes.DEFAULT_TYPE):

    message = update.message

    if not message:
        return

    # Ignore messages from admins
    if await is_admin(update, context):
        return

    text = message.text or message.caption or ""

    has_link = False

    # Telegram detected links
    entities = []

    if message.entities:
        entities.extend(message.entities)

    if message.caption_entities:
        entities.extend(message.caption_entities)

    for entity in entities:

        if entity.type in [
            MessageEntity.URL,
            MessageEntity.TEXT_LINK
        ]:

            has_link = True

            break

    # Normal text link detection
    if LINK_PATTERN.search(text):

        has_link = True

    # Delete message
    if has_link:

        try:

            await message.delete()

            user = update.effective_user

            logger.info(
                f"Link deleted from "
                f"{user.full_name} "
                f"(ID: {user.id})"
            )

        except Exception as e:

            logger.error(
                f"Delete error: {e}"
            )


def build_application():
    """Construct the Guard Bot Application with the link-deletion handler.

    Single source of truth for both standalone ``main()`` and the unified
    ``run.py`` orchestrator. Does NOT call run_polling().
    """
    if not TOKEN:
        raise RuntimeError("GUARD_BOT_TOKEN environment variable not found!")

    application = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    # Check all messages
    application.add_handler(
        MessageHandler(
            filters.ALL,
            delete_link
        )
    )

    return application


# =========================
# Main
# =========================

def main():

    if not TOKEN:

        logger.error(
            "GUARD_BOT_TOKEN environment variable not found!"
        )

        return

    # Telegram bot
    app = build_application()

    print("🛡️ Odvut Guard Bot is running...")

    # IMPORTANT:
    # Do NOT use drop_pending_updates=True
    # stop_signals=() lets an external orchestrator (run.py) control shutdown.
    app.run_polling(stop_signals=())


if __name__ == "__main__":
    main()
