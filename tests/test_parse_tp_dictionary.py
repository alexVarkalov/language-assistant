from __future__ import annotations

import pytest

from scripts.parse_tp_dictionary import fix_lookalikes, german_with_article, parse_dictionary_text

# Shaped like `pdftotext -layout` output of the RU-EN / RU-DE books: front matter, a capitals heading,
# lower-case sub-headings, numbered topics, three columns (the last one a transliteration in a private
# font), wrapped Russian and foreign columns, page footers.
SAMPLE_TEXT = """T&P Books. Русско-немецкий тематический словарь. 9000 слов

ОСНОВНЫЕ ПОНЯТИЯ                                             17
 1. Местоимения                                               17

ОСНОВНЫЕ ПОНЯТИЯ

основные понятия | часть 1

 1. Местоимения

я                       ich                             ivz
ты                      du                              et

 2. Приветствия

привет, приветствие     Gruß (m)                        dqtr
                                                                                        19
T&P Books. Русско-немецкий тематический словарь. 9000 слов

ЧЕЛОВЕК | СРЕДА ОБИТАНИЯ

город

 78. Город. Жизнь в городе

город                 Stadt (f)                           wrar
правила дорожного     Verkehrsregeln (pl)                 typj~pqp~d`km
движения
исходящие сообщения   ausgehenden                         ~sqdf`me`m
                      Nachrichten                         m~uphuyr`m
бочка                 Fass (n), Tonne (f)                 tar
"""


def test_parse_builds_sections_topics_and_words() -> None:
    unparsed: list[str] = []
    sections = parse_dictionary_text(SAMPLE_TEXT, "de", unparsed)

    assert [s["title"] for s in sections] == ["основные понятия | часть 1", "город"]
    assert [(t["number"], t["title"]) for t in sections[0]["topics"]] == [(1, "Местоимения"), (2, "Приветствия")]
    assert sections[0]["topics"][0]["words"] == [{"ru": "я", "foreign": "ich"}, {"ru": "ты", "foreign": "du"}]
    assert sections[0]["topics"][1]["words"] == [{"ru": "привет, приветствие", "foreign": "der Gruß"}]
    assert sections[1]["topics"][0]["words"] == [
        {"ru": "город", "foreign": "die Stadt"},
        {"ru": "правила дорожного движения", "foreign": "die Verkehrsregeln (pl)"},
        {"ru": "исходящие сообщения", "foreign": "ausgehenden Nachrichten"},
        {"ru": "бочка", "foreign": "das Fass, die Tonne"},
    ]
    assert unparsed == []


def test_parse_leaves_english_gender_free() -> None:
    sections = parse_dictionary_text(SAMPLE_TEXT, "en")

    assert sections[1]["topics"][0]["words"][0] == {"ru": "город", "foreign": "Stadt (f)"}


def test_parse_requires_the_body_marker() -> None:
    with pytest.raises(ValueError, match="body start marker"):
        parse_dictionary_text("nothing here", "en")


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("Husten (m)", "der Husten"),
        ("Stadt (f)", "die Stadt"),
        ("Fass (n)", "das Fass"),
        ("Kollege (m), Kollegin (f)", "der Kollege, die Kollegin"),
        ("Selbstmörder (m), -in (f)", "der Selbstmörder, -in (f)"),
        ("Schlafmittel (n) nehmen", "Schlafmittel (n) nehmen"),
        ("grüßen (vi, vt)", "grüßen (vi, vt)"),
    ],
)
def test_german_with_article(printed: str, expected: str) -> None:
    assert german_with_article(printed) == expected


def test_fix_lookalikes_only_touches_latin_text() -> None:
    assert fix_lookalikes("to take \u0430 sleeping pill") == "to take a sleeping pill"
    assert fix_lookalikes("SOS") == "SOS"
