from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import pytest

from vocab_bot.speech import EDGE_DEFAULT_VOICES, EdgeTtsSynthesizer, SpeechError, build_synthesizer


class FakeCommunicate:
    """Stands in for edge_tts.Communicate: no network in tests."""

    chunks: list[dict] = []
    error: Exception | None = None
    created: list[tuple[str, str]] = []

    def __init__(self, text: str, voice: str, **_kwargs: object) -> None:
        FakeCommunicate.created.append((text, voice))

    async def stream(self):  # type: ignore[no-untyped-def]
        if FakeCommunicate.error is not None:
            raise FakeCommunicate.error
        for chunk in FakeCommunicate.chunks:
            yield chunk


@pytest.fixture(autouse=True)
def fake_edge_tts(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeCommunicate.chunks = []
    FakeCommunicate.error = None
    FakeCommunicate.created = []
    monkeypatch.setitem(sys.modules, "edge_tts", SimpleNamespace(Communicate=FakeCommunicate))


def test_edge_joins_the_audio_chunks_and_skips_metadata() -> None:
    FakeCommunicate.chunks = [
        {"type": "audio", "data": b"ab"},
        {"type": "WordBoundary", "offset": 1},
        {"type": "audio", "data": b"cd"},
    ]

    audio = asyncio.run(EdgeTtsSynthesizer().synthesize("kapcie", "pl"))

    assert audio == b"abcd"
    assert FakeCommunicate.created == [("kapcie", "pl-PL-ZofiaNeural")]


@pytest.mark.parametrize("failure", ["raises", "empty"])
def test_edge_failures_become_speech_errors(failure: str) -> None:
    if failure == "raises":
        FakeCommunicate.error = ConnectionError("blocked")

    with pytest.raises(SpeechError):
        asyncio.run(EdgeTtsSynthesizer().synthesize("kapcie", "PL"))


def test_edge_voice_ids_and_unsupported_languages() -> None:
    synth = EdgeTtsSynthesizer({"de": "de-DE-TanjaNeural"})

    assert synth.voice_for("DE") == "edge:de-DE-TanjaNeural"
    assert synth.voice_for("PL") is None
    with pytest.raises(SpeechError):
        asyncio.run(synth.synthesize("kapcie", "PL"))


def test_build_synthesizer_follows_the_settings() -> None:
    edge = build_synthesizer(SimpleNamespace(tts_provider="edge", tts_voices=(("DE", "de-DE-ChristophNeural"),)))  # type: ignore[arg-type]
    assert isinstance(edge, EdgeTtsSynthesizer)
    assert edge.voice_for("DE") == "edge:de-DE-ChristophNeural"
    assert edge.voice_for("PL") == f"edge:{EDGE_DEFAULT_VOICES['PL']}"

    assert build_synthesizer(SimpleNamespace(tts_provider="none", tts_voices=())) is None  # type: ignore[arg-type]
