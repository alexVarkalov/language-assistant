"""
How a card holds more than one translation of the same word.

A word often has several valid translations ("тапочки" → "kapcie", "pantofle"), and the same word can
reach a card from several places: typed into the chat, picked from DeepL's options, or added in bulk
from the wordbank. They all land on one card — cards are keyed by the source word — so the card's
target side is a short list rather than a single string.

Nothing here ever replaces what a card already holds: a translation is added only when the card does
not have it yet, and a stored "kapcie (l.mn.)" is kept in preference to a bare "kapcie", so the
wordbank's grammatical notes survive a later hand-typed save. The same goes for the grammar the
wordbanks write into the word itself: a German article ("der Husten") or an English infinitive marker
("to greet") — DeepL usually answers without them, and "Husten" must not land next to "der Husten".
"""

from __future__ import annotations

import re

SEPARATOR = "; "
MAX_TRANSLATIONS = 4

_PARENTHETICAL = re.compile(r"\([^)]*\)")
_WHITESPACE = re.compile(r"\s+")
# Only in front of a further word: "die" on its own (English "to die") is the translation itself.
_LEADING_GRAMMAR_WORD = re.compile(r"^(?:der|die|das|to) (?=\S)")


def _comparable(translation: str) -> str:
    """The form two translations are judged equal by: no case, notes, article/"to", or stray spacing."""
    plain = _WHITESPACE.sub(" ", _PARENTHETICAL.sub(" ", translation)).strip().lower()
    return _LEADING_GRAMMAR_WORD.sub("", plain)


_LEADING_REFLEXIVE = re.compile(r"^sich (?=\S)")


def same_word_key(word: str) -> str:
    """
    A key under which two spellings of one foreign word match: "der Apfel" / "Apfel", "sich ärgern" /
    "ärgern", "kapcie (l.mn.)" / "Kapcie". For finding a card that already holds a wordbank word.
    """
    return _LEADING_REFLEXIVE.sub("", _comparable(word))


def split_translations(stored: str) -> list[str]:
    return [part.strip() for part in stored.split(";") if part.strip()]


def merge_translations(stored: str, addition: str, *, limit: int = MAX_TRANSLATIONS) -> str:
    """
    Fold `addition` into what a card already stores, and return the new target side.

    Returns `stored` unchanged when the translation is already there (in any spelling), when it is
    blank, or when the card is already holding `limit` of them.
    """
    addition = addition.strip()
    if not addition:
        return stored
    existing = split_translations(stored)
    if not existing:
        return addition
    if _comparable(addition) in {_comparable(part) for part in existing}:
        return stored
    if len(existing) >= limit:
        return stored
    return SEPARATOR.join([*existing, addition])
