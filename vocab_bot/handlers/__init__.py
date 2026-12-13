from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from vocab_bot.handlers.callbacks import on_callback
from vocab_bot.handlers.commands import (
    cmd_allow_user,
    cmd_block_user,
    cmd_locale,
    cmd_menu,
    cmd_reminders,
    cmd_start,
    cmd_timezone,
    cmd_users,
)
from vocab_bot.handlers.documents import CSV_DOCUMENT, on_csv_document
from vocab_bot.handlers.errors import on_error
from vocab_bot.handlers.login import cmd_login
from vocab_bot.handlers.messages import on_text_message
from vocab_bot.handlers.reviews import due_poll
from vocab_bot.handlers.wordbank import cmd_wordbank, on_wordbank_callback

__all__ = ["due_poll", "register_handlers"]


def register_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("locale", cmd_locale))
    application.add_handler(CommandHandler("localization", cmd_locale))
    application.add_handler(CommandHandler("menu", cmd_menu))
    application.add_handler(CommandHandler("settings", cmd_menu))
    application.add_handler(CommandHandler("timezone", cmd_timezone))
    application.add_handler(CommandHandler("tz", cmd_timezone))
    application.add_handler(CommandHandler("reminders", cmd_reminders))
    application.add_handler(CommandHandler("login", cmd_login))
    application.add_handler(CommandHandler("users", cmd_users))
    application.add_handler(CommandHandler("allow_user", cmd_allow_user))
    application.add_handler(CommandHandler("block_user", cmd_block_user))
    application.add_handler(CallbackQueryHandler(on_callback, pattern=r"^(save|dismiss|menu):"))

    settings = application.bot_data.get("settings")
    if settings is not None and settings.wordbank_path is not None:
        application.add_handler(CommandHandler("wordbank", cmd_wordbank))
        application.add_handler(CallbackQueryHandler(on_wordbank_callback, pattern=r"^wb:"))

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text_message))
    application.add_handler(MessageHandler(CSV_DOCUMENT, on_csv_document))
    application.add_error_handler(on_error)
