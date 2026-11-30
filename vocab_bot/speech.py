"""
Text-to-speech providers: the external half of the pronunciation feature.

Everything provider-specific lives here, behind `SpeechSynthesizer`; `services/speech.py` (caching, which
side of a card to speak, text clean-up) only ever talks to that protocol. To use another engine (Piper,
a cloud TTS, ...), add a class with the same three members and a branch in `build_synthesizer()`, then
set `TTS_PROVIDER` — nothing else changes, and its audio never mixes with the old engine's in the cache,
because the cache key includes `voice_for()`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol

from vocab_bot.config import Settings

logger = logging.getLogger(__name__)

# Voices that `edge_tts.list_voices()` actually lists (checked 2026-11-30). Unlisted names such as
# de-DE-KatjaNeural still "work" but silently fall back to some other voice, so stick to listed ones.
EDGE_DEFAULT_VOICES: Mapping[str, str] = {
    "PL": "pl-PL-ZofiaNeural",
    "EN": "en-US-AriaNeural",  # the RU-EN wordbank is the American-English edition
    "DE": "de-DE-TanjaNeural",
    "RU": "ru-RU-SvetlanaNeural",
    "UK": "uk-UA-PolinaNeural",
}


class SpeechError(Exception):
    """The provider could not produce audio (network, service change, unsupported input)."""


class SpeechSynthesizer(Protocol):
    media_type: str  # what `synthesize` returns, e.g. "audio/mpeg"

    def voice_for(self, lang: str) -> str | None:
        """A stable id of the voice used for `lang` (part of the cache key), or None if unsupported."""
        ...

    async def synthesize(self, text: str, lang: str) -> bytes: ...


class EdgeTtsSynthesizer:
    """
    Microsoft's neural voices via the `edge-tts` package (the Edge browser's read-aloud service).

    Free and keyless, but unofficial: it can break or change without notice. The disk cache in
    `SpeechService` keeps every word that was already spoken working if it does.
    """

    media_type = "audio/mpeg"

    def __init__(self, voices: Mapping[str, str] | None = None, *, timeout_seconds: int = 15) -> None:
        self._voices = {lang.upper(): voice for lang, voice in (voices or EDGE_DEFAULT_VOICES).items()}
        self._timeout_seconds = timeout_seconds

    def voice_for(self, lang: str) -> str | None:
        voice = self._voices.get(lang.upper())
        return f"edge:{voice}" if voice else None

    async def synthesize(self, text: str, lang: str) -> bytes:
        import edge_tts  # noqa: PLC0415 — keeps the dependency out of processes that never speak

        voice = self._voices.get(lang.upper())
        if voice is None:
            msg = f"no voice for {lang}"
            raise SpeechError(msg)
        audio = bytearray()
        try:
            communicate = edge_tts.Communicate(
                text, voice, connect_timeout=self._timeout_seconds, receive_timeout=self._timeout_seconds
            )
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
        except Exception as error:  # the package raises its own, aiohttp's and asyncio's errors
            logger.warning("edge-tts failed for %s (%s): %s", lang, voice, error)
            msg = f"edge-tts failed: {error}"
            raise SpeechError(msg) from error
        if not audio:
            msg = "edge-tts returned no audio"
            raise SpeechError(msg)
        return bytes(audio)


def build_synthesizer(settings: Settings) -> SpeechSynthesizer | None:
    """The provider `TTS_PROVIDER` names, or None when pronunciation is switched off."""
    if settings.tts_provider == "edge":
        return EdgeTtsSynthesizer({**EDGE_DEFAULT_VOICES, **dict(settings.tts_voices)})
    return None
