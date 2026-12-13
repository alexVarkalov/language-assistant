"""
Reading a user's word list from a CSV file (a Quizlet export, a spreadsheet saved as CSV).

Each row is one word and its translation, in either order: which cell is in which language is decided
per row by script, the same way a chat message is (`lang_detect.py`), so "dom","дом" and "дом","dom" are
both fine and a header row ("question","answer", "term","definition") falls out on its own — both of its
cells are in one script. Only the first two cells of a row are read; extra columns are ignored.

Pure: no database, no Telegram, no FastAPI. `TranslationService.import_csv` saves what this returns.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from vocab_bot.lang_detect import detect_source_lang

MAX_FILE_BYTES = 512 * 1024
MAX_WORDS = 1000
MAX_CELL_CHARS = 200

_DELIMITERS = ",;\t"


class WordCsvError(ValueError):
    """The file as a whole cannot be imported. `code` is stable: i18n keys and API error codes use it."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class WordPair:
    source_lang: str
    source_text: str
    target_lang: str
    target_text: str


@dataclass(frozen=True)
class ParsedWords:
    pairs: tuple[WordPair, ...]
    # Rows that are not a word pair (one cell, both cells in one script, a cell too long). A header row
    # is not counted.
    skipped: int


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    else:
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
    raise WordCsvError("csv_encoding", "the file is not UTF-8 text")


def _delimiter(text: str) -> str:
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=_DELIMITERS).delimiter
    except csv.Error:
        first_line = sample.split("\n", 1)[0]
        return next((d for d in ("\t", ";") if d in first_line), ",")


def parse_word_csv(data: bytes, lang_a: str, lang_b: str) -> ParsedWords:
    """The word pairs in `data`, each labelled with its languages (one of `lang_a`/`lang_b` per cell)."""
    if len(data) > MAX_FILE_BYTES:
        raise WordCsvError("csv_too_large", f"the file is larger than {MAX_FILE_BYTES // 1024} KB")
    text = _decode(data)
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text)))
    except csv.Error as error:
        raise WordCsvError("csv_unreadable", f"not a CSV file: {error}") from error

    pairs: list[WordPair] = []
    skipped = 0
    first = True
    for row in rows:
        cells = [cell.strip() for cell in row]
        if not any(cells):
            continue
        is_first, first = first, False
        if len(cells) < 2 or not cells[0] or not cells[1]:
            skipped += 1
            continue
        left, right = cells[0], cells[1]
        left_lang = detect_source_lang(left, lang_a, lang_b)
        right_lang = detect_source_lang(right, lang_a, lang_b)
        if left_lang == right_lang:
            if not is_first:  # the first such row is a header
                skipped += 1
            continue
        if len(left) > MAX_CELL_CHARS or len(right) > MAX_CELL_CHARS:
            skipped += 1
            continue
        pairs.append(WordPair(left_lang, left, right_lang, right))

    if not pairs:
        raise WordCsvError("csv_no_words", "no word pairs found in the file")
    if len(pairs) > MAX_WORDS:
        raise WordCsvError("csv_too_many", f"more than {MAX_WORDS} words in one file")
    return ParsedWords(pairs=tuple(pairs), skipped=skipped)
