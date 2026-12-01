from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocab_bot.wordbank import Section, Topic, WordDetails, WordEntry, books, find_topic, load_wordbank

SAMPLE_DATA = [
    {
        "title": "основные понятия | часть 1",
        "topics": [
            {
                "number": 1,
                "title": "Местоимения",
                "words": [{"ru": "я", "pl": "ja", "ipa": "[ja]"}, {"ru": "ты", "pl": "ty", "ipa": "[tɨ]"}],
            }
        ],
    },
    {
        "title": "питание",
        "topics": [{"number": 3, "title": "Продукты", "words": [{"ru": "хлеб", "pl": "chleb (m)", "ipa": "[hlep]"}]}],
    },
]


def test_load_wordbank_builds_frozen_structures(tmp_path: Path) -> None:
    data_file = tmp_path / "dict.json"
    data_file.write_text(json.dumps(SAMPLE_DATA), encoding="utf-8")

    sections = load_wordbank(str(data_file))

    assert sections == (
        Section(
            title="основные понятия | часть 1",
            topics=(
                Topic(
                    number=1,
                    title="Местоимения",
                    words=(WordEntry(ru="я", foreign="ja", ipa="[ja]"), WordEntry(ru="ты", foreign="ty", ipa="[tɨ]")),
                ),
            ),
        ),
        Section(
            title="питание",
            topics=(
                Topic(number=3, title="Продукты", words=(WordEntry(ru="хлеб", foreign="chleb (m)", ipa="[hlep]"),)),
            ),
        ),
    )


def test_find_topic_hit_and_miss(tmp_path: Path) -> None:
    data_file = tmp_path / "dict.json"
    data_file.write_text(json.dumps(SAMPLE_DATA), encoding="utf-8")
    sections = load_wordbank(str(data_file))

    found = find_topic(sections, 3)
    assert found is not None
    section, topic = found
    assert section.title == "питание"
    assert topic.title == "Продукты"

    assert find_topic(sections, 999) is None


def test_load_wordbank_reads_the_language_neutral_format(tmp_path: Path) -> None:
    data = [
        {
            "title": "город",
            "topics": [{"number": 78, "title": "Город", "words": [{"ru": "город", "foreign": "die Stadt"}]}],
        }
    ]
    data_file = tmp_path / "dict.json"
    data_file.write_text(json.dumps(data), encoding="utf-8")

    (section,) = load_wordbank(str(data_file))

    assert section.topics[0].words == (WordEntry(ru="город", foreign="die Stadt", ipa=""),)


BOOKS_DATA = {
    "books": [
        {
            "title": "Goethe A1",
            "sections": [
                {
                    "title": "Еда и напитки (2)",
                    "topics": [
                        {
                            "number": 10001,
                            "title": "Еда и напитки",
                            "words": [
                                {
                                    "ru": "яблоко",
                                    "foreign": "der Apfel",
                                    "details": {"article": "der", "grammar": "die Äpfel", "level": "A1"},
                                    "ref": "goethe:Apfel",
                                },
                                {"ru": "хлеб", "foreign": "das Brot"},
                            ],
                        }
                    ],
                }
            ],
        }
    ]
}


def test_load_wordbank_reads_books_and_word_details(tmp_path: Path) -> None:
    data_file = tmp_path / "goethe.json"
    data_file.write_text(json.dumps(BOOKS_DATA, ensure_ascii=False), encoding="utf-8")

    (section,) = load_wordbank(str(data_file))

    assert section.book == "Goethe A1"
    apple, bread = section.topics[0].words
    assert apple.details == WordDetails(article="der", grammar="die Äpfel", level="A1")
    assert apple.ref == "goethe:Apfel"
    assert bread.details is None and bread.ref is None


def test_load_wordbank_joins_comma_separated_files_in_order(tmp_path: Path) -> None:
    plain = tmp_path / "dict.json"
    plain.write_text(json.dumps(SAMPLE_DATA), encoding="utf-8")
    goethe = tmp_path / "goethe.json"
    goethe.write_text(json.dumps(BOOKS_DATA), encoding="utf-8")

    sections = load_wordbank(f"{plain}, {goethe}")

    assert [section.book for section in sections] == ["", "", "Goethe A1"]
    assert books(sections) == ("", "Goethe A1")
    assert find_topic(sections, 10001) is not None


def test_load_wordbank_rejects_repeated_topic_numbers(tmp_path: Path) -> None:
    plain = tmp_path / "dict.json"
    plain.write_text(json.dumps(SAMPLE_DATA), encoding="utf-8")

    with pytest.raises(ValueError, match="topic numbers repeat"):
        load_wordbank(f"{plain},{plain}")


def test_word_details_round_trip_drops_empty_and_unknown_fields() -> None:
    details = WordDetails.from_json({"grammar": "die Äpfel", "example": "", "unknown": "x"})

    assert details == WordDetails(grammar="die Äpfel")
    assert details.to_json() == {"grammar": "die Äpfel"}
    assert WordDetails.from_json({}) is None
    assert WordDetails.from_json(None) is None
