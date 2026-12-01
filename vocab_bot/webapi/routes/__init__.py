from vocab_bot.webapi.routes.auth import router as auth_router
from vocab_bot.webapi.routes.manifest import router as manifest_router
from vocab_bot.webapi.routes.me import router as me_router
from vocab_bot.webapi.routes.reviews import router as reviews_router
from vocab_bot.webapi.routes.translations import router as translations_router

__all__ = ["auth_router", "manifest_router", "me_router", "reviews_router", "translations_router"]
