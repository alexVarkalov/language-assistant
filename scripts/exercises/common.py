"""What the two extractors share: the request that has Claude read exercise screenshots, and the mapping
of its answer onto the exercise file format (vocab_bot/exercises.py)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

# The owner's choice (2026-12-13). Screenshots are read offline only, never by the bot or the API.
DEFAULT_MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

SYSTEM = """You turn screenshots of language-course exercises into data for a fill-in-the-gap test app.
The exercises drill grammar: each sentence has one or more gaps the learner fills in, usually with an
inflected form of a base form printed in brackets. Copy text exactly as printed, keeping every diacritic."""

PROMPT = """Extract the exercise in the screenshot(s) as JSON.

- title: the exercise's number and heading as printed (e.g. "1.2 Proszę uzupełnić").
- instructions: an instruction line besides the heading, if there is one, else "".
- items, in order, one per sentence:
  - prompt: the sentence with every gap (each box to fill in, including question words) written as ___
    (three underscores). Keep everything else exactly where it is printed, including the base form in
    brackets, e.g. "Czy powiedziałaś ___ (nasz szef), że odchodzisz z pracy?". Leave out the sentence number.
  - answers: the text of each gap, in order (one entry per ___). If the screenshot shows a gap filled in,
    copy it exactly. If a gap is empty, give the grammatically correct form yourself.
  - answers_from_screenshot: true when every answer was copied, false when you worked any of them out.
  - alternatives: for each gap, other answers that are equally correct there (e.g. another word order);
    usually an empty list. Never list misspellings or forms without diacritics."""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "instructions": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "answers": {"type": "array", "items": {"type": "string"}},
                    "answers_from_screenshot": {"type": "boolean"},
                    "alternatives": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                },
                "required": ["prompt", "answers", "answers_from_screenshot", "alternatives"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "instructions", "items"],
    "additionalProperties": False,
}


def image_block(path: Path) -> dict:
    media_type = MEDIA_TYPES.get(path.suffix.lower())
    if media_type is None:
        raise ValueError(f"{path}: use a .png, .jpg, .webp or .gif screenshot")
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


def request_params(images: list[Path], model: str) -> dict:
    """The Messages API parameters (also one Message Batches request's `params`)."""
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        "system": SYSTEM,
        "messages": [
            {"role": "user", "content": [*(image_block(path) for path in images), {"type": "text", "text": PROMPT}]}
        ],
    }


class ExtractionFailed(RuntimeError):
    pass


def extracted_json(message) -> dict:  # type: ignore[no-untyped-def]  # an anthropic Message
    if message.stop_reason == "refusal":
        raise ExtractionFailed(f"Claude declined: {message.stop_details}")
    if message.stop_reason == "max_tokens":
        raise ExtractionFailed("the answer was cut off (max_tokens)")
    text = next((block.text for block in message.content if block.type == "text"), None)
    if text is None:
        raise ExtractionFailed("no text in the answer")
    return json.loads(text)


def to_exercise_json(extracted: dict, *, topic: str, title: str | None = None) -> dict:
    """The file format of vocab_bot/exercises.py: one gap → answer/alternatives, several → lists of them."""
    items = []
    for item in extracted["items"]:
        answers = [answer.strip() for answer in item["answers"]]
        alternatives = [
            [a.strip() for a in others if a.strip() and a.strip() != answer]
            for answer, others in zip(answers, _padded(item.get("alternatives", []), len(answers)), strict=True)
        ]
        entry: dict = {"prompt": item["prompt"].strip()}
        if len(answers) == 1:
            entry["answer"] = answers[0]
            if alternatives[0]:
                entry["alternatives"] = alternatives[0]
        else:
            entry["answers"] = answers
            if any(alternatives):
                entry["alternatives"] = alternatives
        items.append(entry)
    exercise: dict = {"topic": topic, "title": (title or extracted["title"]).strip()}
    if extracted.get("instructions", "").strip():
        exercise["instructions"] = extracted["instructions"].strip()
    exercise["items"] = items
    return exercise


def _padded(alternatives: list, count: int) -> list:
    return (list(alternatives) + [[] for _ in range(count)])[:count]


def summary(extracted: dict) -> str:
    """One line per sentence, the gaps filled in; "?" marks sentences whose answers Claude worked out."""
    lines = []
    for number, item in enumerate(extracted["items"], start=1):
        mark = " " if item.get("answers_from_screenshot") else "?"
        filled = item["prompt"]
        for answer in item["answers"]:
            filled = filled.replace("___", f"[{answer}]", 1)
        lines.append(f"{mark} {number:>2}. {filled}")
    return "\n".join(lines)
