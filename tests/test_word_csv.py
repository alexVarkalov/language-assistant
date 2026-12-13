from __future__ import annotations

import pytest

from vocab_bot.word_csv import MAX_FILE_BYTES, MAX_WORDS, WordCsvError, WordPair, parse_word_csv


def _parse(text: str, encoding: str = "utf-8") -> tuple[tuple[WordPair, ...], int]:
    parsed = parse_word_csv(text.encode(encoding), "PL", "RU")
    return parsed.pairs, parsed.skipped


def test_quizlet_export_with_header_and_quoted_commas() -> None:
    pairs, skipped = _parse('"question","answer"\n"kuchnia","кухня"\n"łazienka","ванная, уборная"\n')
    assert pairs == (
        WordPair("PL", "kuchnia", "RU", "кухня"),
        WordPair("PL", "łazienka", "RU", "ванная, уборная"),
    )
    assert skipped == 0


def test_columns_in_either_order_per_row() -> None:
    pairs, _ = _parse("dom,дом\nкот,kot\n")
    assert pairs == (WordPair("PL", "dom", "RU", "дом"), WordPair("RU", "кот", "PL", "kot"))


@pytest.mark.parametrize("delimiter", ["\t", ";"])
def test_tab_and_semicolon_delimiters(delimiter: str) -> None:
    pairs, _ = _parse(f"dom{delimiter}дом\nkot{delimiter}кот, кошка\n")
    assert [pair.target_text for pair in pairs] == ["дом", "кот, кошка"]


def test_bom_crlf_blank_lines_and_extra_columns() -> None:
    pairs, skipped = _parse("﻿dom,дом,note\r\n\r\nkot,кот\r\n")
    assert [pair.source_text for pair in pairs] == ["dom", "kot"]
    assert skipped == 0


def test_utf16_file() -> None:
    pairs, _ = _parse("dom\tдом\n", encoding="utf-16")
    assert pairs == (WordPair("PL", "dom", "RU", "дом"),)


def test_bad_rows_are_counted_header_is_not() -> None:
    pairs, skipped = _parse("term,definition\ndom,дом\nonly one\nkot,pies\n,кот\n" + "x" * 201 + ",дом\n")
    assert pairs == (WordPair("PL", "dom", "RU", "дом"),)
    assert skipped == 4


def test_not_utf8() -> None:
    with pytest.raises(WordCsvError) as error:
        parse_word_csv("dom,дом\n".encode("cp1251"), "PL", "RU")
    assert error.value.code == "csv_encoding"


def test_no_words() -> None:
    with pytest.raises(WordCsvError) as error:
        _parse("question,answer\n")
    assert error.value.code == "csv_no_words"


def test_too_large() -> None:
    with pytest.raises(WordCsvError) as error:
        parse_word_csv(b"a" * (MAX_FILE_BYTES + 1), "PL", "RU")
    assert error.value.code == "csv_too_large"


def test_too_many_words() -> None:
    with pytest.raises(WordCsvError) as error:
        _parse("".join(f"w{i},слово\n" for i in range(MAX_WORDS + 1)))
    assert error.value.code == "csv_too_many"
