from vocab_bot.webapi.routes.auth import router as auth_router
from vocab_bot.webapi.routes.exercises import router as exercises_router
from vocab_bot.webapi.routes.manifest import router as manifest_router
from vocab_bot.webapi.routes.me import router as me_router
from vocab_bot.webapi.routes.push import router as push_router
from vocab_bot.webapi.routes.reviews import router as reviews_router
from vocab_bot.webapi.routes.settings import router as settings_router
from vocab_bot.webapi.routes.translations import router as translations_router
from vocab_bot.webapi.routes.wordbank import router as wordbank_router

__all__ = [
    "auth_router",
    "exercises_router",
    "manifest_router",
    "me_router",
    "push_router",
    "reviews_router",
    "settings_router",
    "translations_router",
    "wordbank_router",
]
