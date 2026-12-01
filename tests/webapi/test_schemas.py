from __future__ import annotations

from datetime import UTC, datetime

from vocab_bot.persistence import Card
from vocab_bot.services.reviews import build_due_card
from vocab_bot.webapi.schemas import CardDetails, QueueCard

CARD = Card(
    id=1,
    user_id=2,
    source_text="яблоко",
    target_text="der Apfel",
    source_lang="RU",
    target_lang="DE",
    ease_factor=2.5,
    interval_days=0.0,
    repetition=0,
    next_review_at=datetime(2026, 12, 1, tzinfo=UTC),
)


def test_card_details_shows_only_what_the_back_needs() -> None:
    details = CardDetails.from_card(
        {"article": "der", "grammar": "die Äpfel", "example": "Ein Apfel, bitte.", "level": "A1"}
    )

    assert details == CardDetails(grammar="die Äpfel", example="Ein Apfel, bitte.")


def test_card_details_none_when_nothing_to_show() -> None:
    assert CardDetails.from_card(None) is None
    assert CardDetails.from_card({}) is None
    assert CardDetails.from_card({"article": "der", "level": "A1"}) is None


def test_queue_card_carries_details() -> None:
    card = Card(**{**CARD.__dict__, "details": {"grammar": "die Äpfel", "example_translation": "Яблоко, пожалуйста."}})

    queued = QueueCard.from_due(build_due_card(card, "target"))

    assert queued.model_dump()["details"] == {
        "grammar": "die Äpfel",
        "example": None,
        "example_translation": "Яблоко, пожалуйста.",
        "regional": None,
    }
    assert QueueCard.from_due(build_due_card(CARD, "target")).details is None
