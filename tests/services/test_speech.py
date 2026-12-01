from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from vocab_bot.persistence import Card
from vocab_bot.services.reviews import build_due_card
from vocab_bot.services.speech import SpeechService, SpeechUnavailableError, speakable_text, with_article
from vocab_bot.speech import SpeechError

WHEN = datetime(2026, 12, 1, tzinfo=UTC)
# Stored native-first: the Russian word is the source, the Polish one the target.
CARD = Card(
    id=5,
    user_id=7,
    source_text="тапочки",
    target_text="kapcie (l.mn.); pantofle",
    source_lang="RU",
    target_lang="PL",
    ease_factor=2.5,
    interval_days=0.0,
    repetition=0,
    next_review_at=WHEN,
)


class FakeSynthesizer:
    media_type = "audio/mpeg"

    def __init__(self, voices: dict[str, str] | None = None, fail: bool = False) -> None:
        self.voices = voices if voices is not None else {"PL": "zofia", "DE": "tanja"}
        self.fail = fail
        self.calls: list[tuple[str, str]] = []

    def voice_for(self, lang: str) -> str | None:
        voice = self.voices.get(lang.upper())
        return f"fake:{voice}" if voice else None

    async def synthesize(self, text: str, lang: str) -> bytes:
        self.calls.append((text, lang))
        if self.fail:
            msg = "offline"
            raise SpeechError(msg)
        return f"{lang}:{text}".encode()


def _service(
    tmp_path: Path, synth: FakeSynthesizer, card: Card | None = CARD, native: str | None = "RU"
) -> SpeechService:
    repo = AsyncMock()
    repo.get.return_value = card
    return SpeechService(synth, repo, cache_dir=tmp_path, native_lang=native)


@pytest.mark.parametrize(
    ("stored", "spoken"),
    [
        ("kapcie (l.mn.); pantofle", "kapcie"),
        ("to greet (vt)", "to greet"),
        ("der Husten", "der Husten"),
        ("das Fass, die Tonne", "das Fass, die Tonne"),
        ("  Hallo!  ", "Hallo!"),
        ("(m)", ""),
        ("", ""),
    ],
)
def test_speakable_text(stored: str, spoken: str) -> None:
    assert speakable_text(stored) == spoken


def test_speakable_text_is_capped() -> None:
    assert len(speakable_text("a" * 500)) == 120


@pytest.mark.parametrize(("direction", "face"), [("target", "answer"), ("source", "prompt")])
def test_speak_face_is_the_foreign_side(tmp_path: Path, direction: str, face: str) -> None:
    # "target" prompts with the source (Russian) side, so the Polish word is on the answer face.
    service = _service(tmp_path, FakeSynthesizer())

    assert service.speak_face(build_due_card(CARD, direction)) == face  # type: ignore[arg-type]


def test_speak_face_none_without_a_voice(tmp_path: Path) -> None:
    service = _service(tmp_path, FakeSynthesizer(voices={}))

    assert service.speak_face(build_due_card(CARD, "target")) is None


def test_speak_face_handles_a_legacy_foreign_first_card(tmp_path: Path) -> None:
    legacy = replace(CARD, source_text="kapcie", source_lang="PL", target_text="тапочки", target_lang="RU")
    service = _service(tmp_path, FakeSynthesizer())

    # "target" prompts with the source side, which is the Polish one here.
    assert service.speak_face(build_due_card(legacy, "target")) == "prompt"


def test_audio_is_synthesised_once_then_served_from_the_cache(tmp_path: Path) -> None:
    synth = FakeSynthesizer()
    service = _service(tmp_path, synth)

    first = asyncio.run(service.audio_for_card(card_id=5, user_id=7))
    second = asyncio.run(service.audio_for_card(card_id=5, user_id=7))

    assert first is not None and second is not None
    assert first.data == second.data == b"PL:kapcie"
    assert first.media_type == "audio/mpeg"
    assert synth.calls == [("kapcie", "PL")]
    assert len(list(tmp_path.rglob("*.audio"))) == 1
    assert not list(tmp_path.rglob("*.tmp"))


def test_another_voice_does_not_reuse_cached_audio(tmp_path: Path) -> None:
    asyncio.run(_service(tmp_path, FakeSynthesizer({"PL": "zofia"})).audio_for_card(card_id=5, user_id=7))
    marek = FakeSynthesizer({"PL": "marek"})

    asyncio.run(_service(tmp_path, marek).audio_for_card(card_id=5, user_id=7))

    assert marek.calls == [("kapcie", "PL")]


def test_provider_failure_is_reported_and_nothing_is_cached(tmp_path: Path) -> None:
    service = _service(tmp_path, FakeSynthesizer(fail=True))

    with pytest.raises(SpeechUnavailableError):
        asyncio.run(service.audio_for_card(card_id=5, user_id=7))
    assert not list(tmp_path.rglob("*"))


def test_cached_audio_survives_a_provider_outage(tmp_path: Path) -> None:
    asyncio.run(_service(tmp_path, FakeSynthesizer()).audio_for_card(card_id=5, user_id=7))

    audio = asyncio.run(_service(tmp_path, FakeSynthesizer(fail=True)).audio_for_card(card_id=5, user_id=7))

    assert audio is not None and audio.data == b"PL:kapcie"


def test_no_audio_for_a_missing_card_or_an_unvoiced_language(tmp_path: Path) -> None:
    assert asyncio.run(_service(tmp_path, FakeSynthesizer(), card=None).audio_for_card(card_id=5, user_id=7)) is None
    unvoiced = _service(tmp_path, FakeSynthesizer(voices={}))
    assert asyncio.run(unvoiced.audio_for_card(card_id=5, user_id=7)) is None


def test_without_native_lang_the_target_side_is_spoken(tmp_path: Path) -> None:
    synth = FakeSynthesizer()

    asyncio.run(_service(tmp_path, synth, native=None).audio_for_card(card_id=5, user_id=7))

    assert synth.calls == [("kapcie", "PL")]


@pytest.mark.parametrize(
    ("spoken", "article", "said"),
    [
        ("Apfel", "der", "der Apfel"),
        ("der Apfel", "der", "der Apfel"),
        ("Bekannte", "der/die", "Bekannte"),
        ("abfahren", None, "abfahren"),
        ("", "die", ""),
    ],
)
def test_with_article(spoken: str, article: str | None, said: str) -> None:
    assert with_article(spoken, article) == said


def test_a_noun_saved_without_its_article_is_spoken_with_the_one_from_its_details(tmp_path: Path) -> None:
    card = replace(CARD, source_text="яблоко", target_text="Apfel", target_lang="DE", details={"article": "der"})
    synth = FakeSynthesizer()

    asyncio.run(_service(tmp_path, synth, card=card).audio_for_card(card_id=5, user_id=7))

    assert synth.calls == [("der Apfel", "DE")]
