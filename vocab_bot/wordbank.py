"""
Wordbanks: ready-made word lists the user can add to their cards topic by topic (/wordbank).

A deployment can load several files (`WORDBANK_PATH` is a comma-separated list). Each file is either

- the original format, a list of sections ("основные понятия | часть 1" → topics → words), or
- `{"books": [{"title": "Goethe A1", "sections": [...]}, ...]}`, which groups sections into books.

Sections from a plain list belong to a book without a title (`book == ""`). When a deployment has more
than one book the bot first asks which book, then which section; with one book it starts at the sections,
as before.

A word may carry `details` (grammar, an example sentence with its translation, a regional note) and a
`ref` naming its source entry (e.g. "goethe:Apfel"); both are copied onto the card it becomes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class WordDetails:
    """What a card's back shows besides the translation. All optional."""

    article: str | None = None  # "der", "die", "das", "der/die": lets pronunciation say the article
    grammar: str | None = None  # "die Äpfel" / "fährt ab · fuhr ab · ist abgefahren"
    example: str | None = None  # a sentence in the foreign language
    example_translation: str | None = None
    regional: str | None = None  # "(D) → A, CH: Matura"
    level: str | None = None  # "A1"

    def to_json(self) -> dict[str, str]:
        return {key: value for key, value in self.__dict__.items() if value}

    @classmethod
    def from_json(cls, raw: dict | None) -> WordDetails | None:
        if not raw:
            return None
        known = {key: str(value) for key, value in raw.items() if key in cls.__dataclass_fields__ and value}
        return cls(**known) if known else None


@dataclass(frozen=True)
class WordEntry:
    """One dictionary line: the Russian word and its translation into the deployment's other language."""

    ru: str
    foreign: str
    ipa: str = ""
    details: WordDetails | None = None
    ref: str | None = None


def _word_entry(raw: dict) -> WordEntry:
    # The RU-PL file predates other languages and names the foreign side "pl"; newer files use "foreign".
    foreign = raw["foreign"] if "foreign" in raw else raw["pl"]
    return WordEntry(
        ru=raw["ru"],
        foreign=foreign,
        ipa=raw.get("ipa", ""),
        details=WordDetails.from_json(raw.get("details")),
        ref=raw.get("ref") or None,
    )


@dataclass(frozen=True)
class Topic:
    number: int
    title: str
    words: tuple[WordEntry, ...]


@dataclass(frozen=True)
class Section:
    title: str
    topics: tuple[Topic, ...]
    book: str = field(default="")


def _sections(raw_sections: list[dict], book: str) -> tuple[Section, ...]:
    return tuple(
        Section(
            title=raw_section["title"],
            topics=tuple(
                Topic(
                    number=raw_topic["number"],
                    title=raw_topic["title"],
                    words=tuple(_word_entry(raw_word) for raw_word in raw_topic["words"]),
                )
                for raw_topic in raw_section["topics"]
            ),
            book=book,
        )
        for raw_section in raw_sections
    )


def load_wordbank(path: str) -> tuple[Section, ...]:
    """One file, or several separated by commas; topic numbers must be unique across them."""
    sections: list[Section] = []
    for single in (part.strip() for part in path.split(",")):
        if not single:
            continue
        with open(single, encoding="utf-8") as handle:
            raw = json.load(handle)
        if isinstance(raw, dict):
            for raw_book in raw["books"]:
                sections.extend(_sections(raw_book["sections"], raw_book["title"]))
        else:
            sections.extend(_sections(raw, ""))
    numbers = [topic.number for section in sections for topic in section.topics]
    if len(numbers) != len(set(numbers)):
        msg = f"topic numbers repeat across the wordbank files in {path!r}"
        raise ValueError(msg)
    return tuple(sections)


def books(sections: tuple[Section, ...]) -> tuple[str, ...]:
    """The books in file order ("" for sections from a plain list)."""
    return tuple(dict.fromkeys(section.book for section in sections))


def find_topic(sections: tuple[Section, ...], topic_number: int) -> tuple[Section, Topic] | None:
    for section in sections:
        for topic in section.topics:
            if topic.number == topic_number:
                return section, topic
    return None
