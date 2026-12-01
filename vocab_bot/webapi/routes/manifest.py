"""
The web app manifest that makes the Mini App installable as a home-screen app.

It is served by the API rather than as a static file because the three deployments share one frontend
build but should install under different names ("Vocab DE", "Vocab EN", ...).
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from vocab_bot.webapi.deps import SettingsDep

router = APIRouter()

THEME_COLOR = "#2481cc"


@router.get("/manifest.webmanifest")
async def manifest(settings: SettingsDep) -> JSONResponse:
    pair = (settings.source_lang, settings.target_lang)
    foreign = [lang for lang in pair if lang != settings.native_lang]
    short = foreign[0] if len(foreign) == 1 else "↔".join(pair)
    body = {
        "name": f"Vocab {'↔'.join(pair)}",
        "short_name": f"Vocab {short}",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": THEME_COLOR,
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    return JSONResponse(body, media_type="application/manifest+json")
