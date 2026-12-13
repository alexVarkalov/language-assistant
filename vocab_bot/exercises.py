"""
Grammar tests: fill-in-the-gap exercises the user takes in the app's Tests tab.

Exercises are content files, like the wordbank: one JSON file per exercise in the directory named by
`EXERCISES_PATH`, written offline (from textbook screenshots by `scripts/exercises/extract.py` or
`scripts/exercises/import_folders.py`, or by hand) and deployed out-of-band. They are derived from
copyrighted course material, so they live under `data/` and are never committed. The file name (without
`.json`) is the exercise's id, which results in the database refer to: renaming a file starts its results over.

    {
      "topic": "Celownik",                        # the app lists topics first, then their exercises
      "title": "1.3 Proszę uzupełnić",
      "instructions": "Wpisz formę w celowniku.", # optional
      "items": [
        {"prompt": "Pożyczyłam pieniądze ___ (twoja siostra).", "answer": "Twojej siostrze"},
        {"prompt": "___ pomaga Kasia? ___ (pani Anna)", "answers": ["Komu", "Pani Annie"]},
        {"prompt": "Kogo kochasz? ___.", "hint": "mój mąż i moje dziecko",
         "answer": "Mojego męża i moje dziecko", "alternatives": ["Moje dziecko i mojego męża"]}
      ]
    }

A prompt has one or more gaps, each three or more underscores. One gap: `answer` (a string) and optional
`alternatives` (further accepted answers). Several gaps: `answers`, one per gap in order, and optional
`alternatives`, a list per gap. The base form is best left in the prompt where the book prints it,
"(twoja siostra)"; `hint` is the alternative for a form shown after the sentence.

Every gap is answered and scored on its own; across an exercise gaps are numbered 0, 1, 2, ... in reading
order (the "gap index" runs and answers refer to). Checking ignores case, surrounding whitespace, repeated
inner spaces and a trailing full stop, but not diacritics: "zielona herbate" is wrong.

This module is pure (no I/O beyond reading the files) so both the API and the offline scripts use it.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

GAP = re.compile(r"_{3,}")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
MAX_ITEMS = 100
MAX_GAPS_PER_ITEM = 10
MAX_TEXT = 500


class ExerciseFormatError(ValueError):
    """An exercise file the loader refuses; the message names the file and what is wrong."""


@dataclass(frozen=True)
class Gap:
    answers: tuple[str, ...]  # the first is the one shown when the user runs out of tries

    @property
    def answer(self) -> str:
        return self.answers[0]


@dataclass(frozen=True)
class ExerciseItem:
    """One sentence: `parts` is the text around its gaps (always one more part than gaps)."""

    parts: tuple[str, ...]
    gaps: tuple[Gap, ...]
    hint: str | None = None


@dataclass(frozen=True)
class Exercise:
    id: str
    topic: str
    title: str
    instructions: str | None
    items: tuple[ExerciseItem, ...]

    @property
    def gaps(self) -> tuple[Gap, ...]:
        """Every gap of the exercise in reading order; a gap index points into this."""
        return tuple(gap for item in self.items for gap in item.gaps)


def normalize_answer(text: str) -> str:
    """The form two answers are compared in: NFC, case-folded, single spaces, no trailing full stop.

    NFC first, so an "ą" typed as "a" + combining ogonek (some keyboards) equals the precomposed one;
    nothing strips diacritics.
    """
    text = unicodedata.normalize("NFC", text)
    text = " ".join(text.split()).casefold()
    return text.removesuffix(".").rstrip()


def is_correct(given: str, gap: Gap) -> bool:
    answer = normalize_answer(given)
    return answer != "" and any(answer == normalize_answer(accepted) for accepted in gap.answers)


def slugify(text: str) -> str:
    """ "Czas przeszły -ąć" → "czas-przeszly-ac": an id-safe ASCII form of a Polish (or any Latin) name."""
    text = text.replace("ł", "l").replace("Ł", "L")
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9.]+", "-", ascii_text.lower()).strip("-.")


def parse_exercise(exercise_id: str, raw: object, *, source: str = "") -> Exercise:
    where = source or exercise_id

    def fail(message: str) -> ExerciseFormatError:
        return ExerciseFormatError(f"{where}: {message}")

    if not ID_PATTERN.match(exercise_id):
        raise fail("the file name must be lowercase letters, digits, '.', '_' or '-' (it is the exercise id)")
    if not isinstance(raw, dict):
        raise fail("expected a JSON object")
    topic = _text(raw.get("topic"), "topic", fail, required=True) or ""
    title = _text(raw.get("title"), "title", fail, required=True) or ""
    instructions = _text(raw.get("instructions"), "instructions", fail)
    raw_items = raw.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise fail("'items' must be a non-empty list")
    if len(raw_items) > MAX_ITEMS:
        raise fail(f"at most {MAX_ITEMS} items")
    items = tuple(_item(number, entry, fail) for number, entry in enumerate(raw_items, start=1))
    return Exercise(id=exercise_id, topic=topic, title=title, instructions=instructions, items=items)


def _item(number: int, raw: object, fail) -> ExerciseItem:  # type: ignore[no-untyped-def]
    name = f"item {number}"
    if not isinstance(raw, dict):
        raise fail(f"{name}: expected an object")
    prompt = _text(raw.get("prompt"), f"{name}: 'prompt'", fail, required=True) or ""
    parts = tuple(GAP.split(prompt))
    gap_count = len(parts) - 1
    if gap_count == 0:
        raise fail(f"{name}: the prompt has no gap '___'")
    if gap_count > MAX_GAPS_PER_ITEM:
        raise fail(f"{name}: at most {MAX_GAPS_PER_ITEM} gaps")
    hint = _text(raw.get("hint"), f"{name}: 'hint'", fail)

    if "answers" in raw:
        answers = raw["answers"]
        if not isinstance(answers, list) or not all(isinstance(a, str) and a.strip() for a in answers):
            raise fail(f"{name}: 'answers' must be a list of non-empty strings")
        alternatives = raw.get("alternatives", [[] for _ in answers])
        if not isinstance(alternatives, list) or len(alternatives) != len(answers):
            raise fail(f"{name}: 'alternatives' needs one list per gap")
    else:
        answer = _text(raw.get("answer"), f"{name}: 'answer'", fail, required=True) or ""
        answers = [answer]
        alternatives = [raw.get("alternatives", [])]
    if len(answers) != gap_count:
        raise fail(f"{name}: the prompt has {gap_count} gap(s) but {len(answers)} answer(s)")
    gaps = []
    for answer, others in zip(answers, alternatives, strict=True):
        if not isinstance(others, list) or not all(isinstance(a, str) and a.strip() for a in others):
            raise fail(f"{name}: alternatives must be lists of non-empty strings")
        if len(answer) > MAX_TEXT:
            raise fail(f"{name}: an answer is longer than {MAX_TEXT} characters")
        gaps.append(Gap(answers=tuple(dict.fromkeys([answer.strip(), *(a.strip() for a in others)]))))
    return ExerciseItem(parts=parts, gaps=tuple(gaps), hint=hint)


def _text(value: object, name: str, fail, *, required: bool = False) -> str | None:  # type: ignore[no-untyped-def]
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise fail(f"{name} is required")
        return None
    if not isinstance(value, str):
        raise fail(f"{name} must be a string")
    if len(value) > MAX_TEXT:
        raise fail(f"{name} is longer than {MAX_TEXT} characters")
    return value.strip()


def load_exercise_file(path: Path) -> Exercise:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ExerciseFormatError(f"{path.name}: not valid JSON ({error})") from error
    return parse_exercise(path.stem, raw, source=path.name)


def load_exercises(directory: str | Path) -> tuple[Exercise, ...]:
    """Every `*.json` in the directory but hidden ones, by topic, then id; the first bad file stops the load."""
    root = Path(directory)
    if not root.is_dir():
        raise ExerciseFormatError(f"EXERCISES_PATH is not a directory: {root}")
    # Hidden files are skipped: the bulk import keeps its batch state in ".import-batch.json" there.
    exercises = [load_exercise_file(path) for path in sorted(root.glob("*.json")) if not path.name.startswith(".")]
    return tuple(sorted(exercises, key=lambda exercise: (exercise.topic.casefold(), _natural(exercise.id))))


def _natural(text: str) -> tuple[tuple[int, int | str], ...]:
    """ "1.10" after "1.9": digit runs compare as numbers."""
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", text) if part)
