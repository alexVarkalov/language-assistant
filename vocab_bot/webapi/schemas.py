from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_serializer

from vocab_bot.services import DueCard, GradeResult


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class ErrorResponse(BaseModel):
    error: str
    message: str


class LoginRequest(BaseModel):
    code: str = Field(max_length=32)


class LoginResponse(BaseModel):
    token: str


class LangPair(BaseModel):
    source: str
    target: str


class MeResponse(BaseModel):
    telegram_id: int
    locale: str
    timezone: str
    lang_pair: LangPair
    due_count: int
    short_review_interval_minutes: int
    has_wordbank: bool = False  # the app shows its Words tab only when this deployment has WORDBANK_PATH
    has_exercises: bool = False  # the Tests tab, only with EXERCISES_PATH
    # VAPID public key (applicationServerKey) when this deployment sends Web Push; None hides the switch.
    push_key: str | None = None


class CardDetails(BaseModel):
    """Extra lines for the card's back, from a wordbank entry (vocab_bot/wordbank.py WordDetails)."""

    grammar: str | None = None  # "die Äpfel" / "fährt ab · fuhr ab · ist abgefahren"
    example: str | None = None
    example_translation: str | None = None
    regional: str | None = None

    @classmethod
    def from_card(cls, details: dict[str, str] | None) -> CardDetails | None:
        if not details:
            return None
        shown = cls(
            grammar=details.get("grammar"),
            example=details.get("example"),
            example_translation=details.get("example_translation"),
            regional=details.get("regional"),
        )
        return shown if shown.model_dump(exclude_none=True) else None


class QueueCard(BaseModel):
    id: int
    direction: Literal["source", "target"]
    prompt_text: str
    prompt_lang: str
    answer_text: str
    answer_lang: str
    repetition: int
    interval_days: float
    next_review_at: datetime
    # When each grade would bring the card back, keyed by quality ("0", "2", "3", "5"): button labels.
    previews: dict[str, str] = {}
    # Which face has a speaker button ("prompt" / "answer"), or None: no voice for the foreign language,
    # or pronunciation off. Audio: GET /api/reviews/{id}/audio.
    speak: Literal["prompt", "answer"] | None = None
    # Grammar and an example for the back, for wordbank cards that have them; None otherwise.
    details: CardDetails | None = None

    @field_serializer("next_review_at")
    def _serialize_next_review_at(self, value: datetime) -> str:
        return _iso_utc(value)

    @classmethod
    def from_due(cls, due: DueCard, speak: Literal["prompt", "answer"] | None = None) -> QueueCard:
        return cls(
            id=due.card.id,
            direction=due.direction,
            prompt_text=due.prompt_text,
            prompt_lang=due.prompt_lang,
            answer_text=due.answer_text,
            answer_lang=due.answer_lang,
            repetition=due.card.repetition,
            interval_days=due.card.interval_days,
            next_review_at=due.card.next_review_at,
            previews={str(quality): _iso_utc(when) for quality, when in due.previews.items()},
            speak=speak,
            details=CardDetails.from_card(due.card.details),
        )


class QueueResponse(BaseModel):
    cards: list[QueueCard]
    total_due: int


class GradeRequest(BaseModel):
    # Again / Hard / Good / Easy. Hard (2) came with FSRS; older cached app builds send only 0/3/5.
    quality: Literal[0, 2, 3, 5]


class KnownResponse(BaseModel):
    card_id: int
    known: bool


class GradeResponse(BaseModel):
    card_id: int
    next_review_at: datetime
    interval_days: float
    ease_factor: float
    repetition: int

    @field_serializer("next_review_at")
    def _serialize_next_review_at(self, value: datetime) -> str:
        return _iso_utc(value)

    @classmethod
    def from_result(cls, card_id: int, result: GradeResult) -> GradeResponse:
        return cls(
            card_id=card_id,
            next_review_at=result.next_review_at,
            interval_days=result.interval_days,
            ease_factor=result.ease_factor,
            repetition=result.repetition,
        )


class TranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class TranslationResponse(BaseModel):
    """A translation waiting to be saved: `id` is the pending translation, `options` the DeepL variants."""

    id: str
    source_text: str
    source_lang: str
    target_lang: str
    options: list[str]


class SaveTranslationRequest(BaseModel):
    option_index: int = Field(default=0, ge=0, le=50)


class SavedCardResponse(BaseModel):
    source_text: str
    target_text: str
    source_lang: str
    target_lang: str
    first_review_at: datetime

    @field_serializer("first_review_at")
    def _serialize_first_review_at(self, value: datetime) -> str:
        return _iso_utc(value)


class WordbankTopicSummary(BaseModel):
    number: int
    title: str
    word_count: int
    added_count: int  # words of this topic the user already has as cards


class WordbankSection(BaseModel):
    title: str
    topics: list[WordbankTopicSummary]


class WordbankBook(BaseModel):
    title: str  # "" for sections from a file without books (the app shows its own name for it)
    sections: list[WordbankSection]


class WordbankResponse(BaseModel):
    books: list[WordbankBook]


class WordbankWord(BaseModel):
    ru: str
    foreign: str
    in_cards: bool  # the user already has this word as a card (the app shows it ticked and greyed out)


class WordbankTopicResponse(BaseModel):
    number: int
    title: str
    book: str
    section: str
    words: list[WordbankWord]
    added_count: int


class WordbankAddRequest(BaseModel):
    # The foreign side of each word to add, as listed by GET /api/wordbank/topics/{n}. No body: all words.
    words: list[str] = Field(min_length=1, max_length=1000)


class CsvImportResponse(BaseModel):
    added: int
    existing: int
    skipped: int
    first_review_at: datetime

    @field_serializer("first_review_at")
    def _serialize_first_review_at(self, value: datetime) -> str:
        return _iso_utc(value)


class WordbankAddResponse(BaseModel):
    topic_title: str
    added: int
    skipped: int
    enriched: int
    folded: int
    first_review_at: datetime

    @field_serializer("first_review_at")
    def _serialize_first_review_at(self, value: datetime) -> str:
        return _iso_utc(value)


class ReminderOption(BaseModel):
    value: int
    times: list[str]  # local wall-clock times, "09:00"


class SettingsResponse(BaseModel):
    locale: str
    locales: list[str]
    timezone: str | None  # None: never set, reminders use UTC
    reminders_per_day: int
    daily_reminder_time: str  # "HH:MM", local: when the once-a-day reminder goes out (the default or the user's)
    reminder_options: list[ReminderOption]


class SettingsUpdate(BaseModel):
    """Only the fields that are present change."""

    locale: str | None = Field(default=None, max_length=8)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    reminders_per_day: int | None = None
    daily_reminder_time: str | None = Field(default=None, max_length=5)  # "HH:MM"; also sets reminders_per_day=1


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=256)
    auth: str = Field(min_length=1, max_length=256)


class PushSubscriptionIn(BaseModel):
    """`PushSubscription.toJSON()` from the browser (expirationTime is ignored)."""

    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushKeys


class PushUnsubscribe(BaseModel):
    endpoint: str = Field(min_length=1, max_length=2048)


class PushTestResponse(BaseModel):
    delivered: int  # devices the push services accepted the test for


class ExerciseSummary(BaseModel):
    """A grammar test in the Tests list, with the user's results (None/0 until they finish a run)."""

    id: str
    topic: str
    title: str
    gap_count: int
    runs: int = 0
    best_score: int | None = None
    last_score: int | None = None
    last_finished_at: datetime | None = None

    @field_serializer("last_finished_at")
    def _serialize_last_finished_at(self, value: datetime | None) -> str | None:
        return None if value is None else _iso_utc(value)


class ExercisesResponse(BaseModel):
    exercises: list[ExerciseSummary]
    max_tries: int


class ExerciseItemOut(BaseModel):
    """One sentence: its text around the gaps (`parts`, one more than `gaps`) and each gap's index in the
    exercise (what answers refer to). Never the answers."""

    parts: list[str]
    gaps: list[int]
    hint: str | None = None


class ExerciseResponse(BaseModel):
    id: str
    topic: str
    title: str
    instructions: str | None = None
    items: list[ExerciseItemOut]
    gap_count: int
    max_tries: int


class ExerciseRunResponse(BaseModel):
    run_id: int
    exercise_id: str
    total: int


class ExerciseAnswerRequest(BaseModel):
    gap_index: int = Field(ge=0)
    answer: str = Field(min_length=1, max_length=200)


class ExerciseAnswerResponse(BaseModel):
    gap_index: int
    correct: bool
    status: Literal["correct", "retry", "failed"]
    tries_used: int
    tries_left: int
    answer: str | None = None  # the expected answer, once the gap is settled
    finished: bool
    score: int
    total: int
