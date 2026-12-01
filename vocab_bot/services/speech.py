"""
Pronunciation of review cards: which side to speak, what exactly to say, and a disk cache of the audio.

Provider-agnostic: it only uses the `SpeechSynthesizer` protocol from `vocab_bot/speech.py`. Each clip is
synthesised once and kept under `TTS_CACHE_DIR`, keyed by voice + text, so a repeat is instant, costs no
provider call, and keeps working if the provider goes away.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from vocab_bot.repositories import CardRepository
from vocab_bot.services.reviews import DueCard
from vocab_bot.speech import SpeechSynthesizer
from vocab_bot.translations import split_translations

# Which face of the card in the app carries the speaker button.
SpeakFace = Literal["prompt", "answer"]

MAX_SPOKEN_CHARS = 120
_PARENTHETICAL = re.compile(r"\([^)]*\)")
_ARTICLE = re.compile(r"^(?:der|die|das)\b", re.IGNORECASE)
_WHITESPACE = re.compile(r"\s+")


def speakable_text(text: str) -> str:
    """
    What to read out for a card side: its first translation, without grammar notes.

    "kapcie (l.mn.); pantofle" → "kapcie"; "to greet (vt)" → "to greet". Articles stay ("der Husten"):
    hearing the noun with its article is the point.
    """
    first = next(iter(split_translations(text)), "")
    spoken = _WHITESPACE.sub(" ", _PARENTHETICAL.sub(" ", first)).strip(" ,;")
    return spoken[:MAX_SPOKEN_CHARS]


def with_article(spoken: str, article: str | None) -> str:
    """
    "Apfel" + "der" → "der Apfel": a noun is heard with its article even when the card was saved without
    one (typed in the chat) and only its wordbank details know it. "der/die" (Bekannte) is left alone:
    it is not one word to say, and the card already reads "der/die Bekannte" when it came from the list.
    """
    if not article or "/" in article or not spoken or _ARTICLE.match(spoken):
        return spoken
    return f"{article} {spoken}"


@dataclass(frozen=True)
class SpeechAudio:
    data: bytes
    media_type: str


class SpeechUnavailableError(Exception):
    """The provider failed and there is nothing cached for this text."""


class SpeechService:
    def __init__(
        self,
        synthesizer: SpeechSynthesizer,
        card_repo: CardRepository,
        *,
        cache_dir: Path,
        native_lang: str | None,
    ) -> None:
        self._synthesizer = synthesizer
        self._card_repo = card_repo
        self._cache_dir = cache_dir
        self._native_lang = native_lang.upper() if native_lang else None

    def _spoken_lang(self, source_lang: str, target_lang: str) -> str:
        """The language worth hearing: the foreign side. Without NATIVE_LANG, the target side."""
        if self._native_lang is not None and target_lang.upper() == self._native_lang:
            return source_lang.upper()
        return target_lang.upper()

    def speak_face(self, due: DueCard) -> SpeakFace | None:
        """Which face of a queued card gets the speaker button, or None if its language has no voice."""
        lang = self._spoken_lang(due.card.source_lang, due.card.target_lang)
        if self._synthesizer.voice_for(lang) is None:
            return None
        if due.prompt_lang.upper() == lang:
            return "prompt"
        if due.answer_lang.upper() == lang:
            return "answer"
        return None

    async def audio_for_card(self, *, card_id: int, user_id: int) -> SpeechAudio | None:
        """The foreign side of the user's card as audio; None if no such card or nothing speakable."""
        card = await self._card_repo.get(card_id, user_id)
        if card is None:
            return None
        lang = self._spoken_lang(card.source_lang, card.target_lang)
        text = speakable_text(card.source_text if lang == card.source_lang.upper() else card.target_text)
        text = with_article(text, (card.details or {}).get("article"))
        voice = self._synthesizer.voice_for(lang)
        if not text or voice is None:
            return None
        return await self._cached(voice, lang, text)

    async def _cached(self, voice: str, lang: str, text: str) -> SpeechAudio:
        key = hashlib.sha256(f"{voice}\n{text}".encode()).hexdigest()
        path = self._cache_dir / key[:2] / f"{key}.audio"
        media_type = self._synthesizer.media_type
        if path.exists():
            return SpeechAudio(await asyncio.to_thread(path.read_bytes), media_type)
        try:
            data = await self._synthesizer.synthesize(text, lang)
        except Exception as error:
            raise SpeechUnavailableError(str(error)) from error
        await asyncio.to_thread(_write_atomically, path, data)
        return SpeechAudio(data, media_type)


def _write_atomically(path: Path, data: bytes) -> None:
    # Two requests for the same new word may race; each writes its own temp file and the rename is atomic,
    # so a reader never sees half a clip.
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
