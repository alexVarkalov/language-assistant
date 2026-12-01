"""Goethe build records → wordbank file (scripts/goethe/export_wordbank.py)."""

from __future__ import annotations

from scripts.goethe.export_wordbank import export, foreign_side, grammar_line, russian_side


def _record(lemma: str, sense_no: int = 1, **overrides: object) -> dict:
    record = {
        "id": f"goethe:{lemma}:{sense_no}",
        "lemma": lemma,
        "pos": "noun",
        "article": "der",
        "plural": "die Äpfel",
        "number": None,
        "present_3sg": None,
        "praeteritum": None,
        "perfekt": None,
        "reflexive": False,
        "regional": None,
        "level": "A1",
        "sense_no": sense_no,
        "examples": [{"de": "Ein Apfel, bitte.", "ru": "Яблоко, пожалуйста."}],
        "ru": ["яблоко"],
        "topic": "food",
        "word_group": None,
    }
    record.update(overrides)
    return record


def test_foreign_side_is_the_word_as_said() -> None:
    assert foreign_side(_record("Apfel")) == "der Apfel"
    assert foreign_side(_record("Eltern", number="plural_only", article="die")) == "die Eltern"
    assert foreign_side(_record("ärgern", pos="verb", article=None, reflexive=True)) == "sich ärgern"
    assert foreign_side(_record("schnell", pos="adj", article=None)) == "schnell"


def test_russian_side_takes_the_first_equivalent_of_each_sense() -> None:
    senses = [{"ru": ["но", "а"]}, {"ru": ["однако"]}, {"ru": ["но"]}, {"ru": ["же"]}, {"ru": ["ведь"]}]
    assert russian_side(senses) == "но; однако; же"
    assert russian_side([{"ru": ["предложение", "ассортимент", "оферта"]}]) == "предложение; ассортимент"


def test_grammar_line() -> None:
    assert grammar_line(_record("Apfel")) == "die Äpfel"
    assert grammar_line(_record("Dank", number="singular_only", plural=None)) == "только ед. ч."
    verb = _record("abfahren", pos="verb", present_3sg="fährt ab", praeteritum="fuhr ab", perfekt="ist abgefahren.")
    assert grammar_line(verb) == "fährt ab · fuhr ab · ist abgefahren"


def test_export_groups_words_into_books_themes_and_batches() -> None:
    records = [_record(f"Wort{i:02}", examples=[]) for i in range(31)]
    records += [
        _record("aber", pos="conj", article=None, level="B1", topic="function_words", sense_no=n) for n in (1, 2)
    ]

    data = export(records)

    a1, a2, b1 = data["books"]
    assert [a1["title"], a2["title"], b1["title"]] == ["Goethe A1", "Goethe A2", "Goethe B1"]
    (food,) = a1["sections"]
    assert food["title"] == "Еда и напитки (31)"
    assert [len(topic["words"]) for topic in food["topics"]] == [16, 15]  # 31 words → two even batches
    assert [topic["number"] for topic in food["topics"]] == [10001, 10002]
    assert a2["sections"] == []
    (aber,) = b1["sections"][0]["topics"][0]["words"]
    assert aber["ref"] == "goethe:aber"
    assert aber["details"]["example"] == "Ein Apfel, bitte."
