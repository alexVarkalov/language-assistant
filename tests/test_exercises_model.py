from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocab_bot.exercises import (
    ExerciseFormatError,
    Gap,
    is_correct,
    load_exercises,
    normalize_answer,
    parse_exercise,
    slugify,
)

GAP = Gap(answers=("Zieloną herbatę",))


def _raw(**overrides: object) -> dict:
    raw: dict = {
        "topic": "Biernik",
        "title": "1.2 Proszę uzupełnić",
        "items": [{"prompt": "Co lubisz pić? ___ (zielona herbata).", "answer": "Zieloną herbatę"}],
    }
    raw.update(overrides)
    return raw


@pytest.mark.parametrize("given", ["Zieloną herbatę", "zieloną herbatę", "  ZIELONĄ   HERBATĘ ", "zieloną herbatę."])
def test_case_spacing_and_a_full_stop_do_not_matter(given: str) -> None:
    assert is_correct(given, GAP)


@pytest.mark.parametrize("given", ["zielona herbate", "zielona herbatę", "zieloną herbata", "", "   "])
def test_diacritics_and_endings_must_match(given: str) -> None:
    assert not is_correct(given, GAP)


def test_decomposed_diacritics_equal_precomposed_ones() -> None:
    assert is_correct("zieloną herbatę", GAP)
    assert normalize_answer("Ą") == "ą"


def test_one_gap_with_alternatives() -> None:
    exercise = parse_exercise(
        "x", _raw(items=[{"prompt": "Kogo kochasz? ___", "answer": "Mojego męża", "alternatives": ["Męża"]}])
    )
    (gap,) = exercise.gaps
    assert gap.answers == ("Mojego męża", "Męża")
    assert gap.answer == "Mojego męża"
    assert is_correct("męża", gap)


def test_several_gaps_in_one_sentence() -> None:
    exercise = parse_exercise(
        "x",
        _raw(
            items=[
                {"prompt": "Co pijesz? ___ (herbata).", "answer": "Herbatę"},
                {
                    "prompt": "___ pomaga Kasia? ___ (pani Anna)",
                    "answers": ["Komu", "Pani Annie"],
                    "alternatives": [["Czemu"], []],
                },
            ]
        ),
    )
    second = exercise.items[1]
    assert second.parts == ("", " pomaga Kasia? ", " (pani Anna)")
    assert [gap.answers for gap in exercise.gaps] == [("Herbatę",), ("Komu", "Czemu"), ("Pani Annie",)]


def test_parse_keeps_topic_and_instructions() -> None:
    exercise = parse_exercise("biernik-1.2", _raw(instructions="Wpisz.", hint=None))
    assert (exercise.id, exercise.topic, exercise.instructions) == ("biernik-1.2", "Biernik", "Wpisz.")
    (item,) = exercise.items
    assert item.parts == ("Co lubisz pić? ", " (zielona herbata).")


@pytest.mark.parametrize(
    ("exercise_id", "raw", "message"),
    [
        ("Bad Name", _raw(), "file name"),
        ("x", [], "JSON object"),
        ("x", _raw(topic=""), "topic is required"),
        ("x", _raw(title=""), "title is required"),
        ("x", _raw(items=[]), "non-empty list"),
        ("x", _raw(items=[{"prompt": "no gap", "answer": "a"}]), "no gap"),
        ("x", _raw(items=[{"prompt": "___ and ___", "answer": "a"}]), "2 gap\\(s\\) but 1 answer"),
        ("x", _raw(items=[{"prompt": "___ and ___", "answers": ["a"]}]), "2 gap\\(s\\) but 1 answer"),
        ("x", _raw(items=[{"prompt": "___ ___", "answers": ["a", "b"], "alternatives": [[]]}]), "one list per gap"),
        ("x", _raw(items=[{"prompt": "a ___"}]), "'answer' is required"),
        ("x", _raw(items=[{"prompt": "a ___", "answer": "b", "alternatives": "c"}]), "alternatives"),
        ("x", _raw(items=[{"prompt": "a ___", "answer": 5}]), "must be a string"),
    ],
)
def test_bad_exercises_are_refused_with_the_reason(exercise_id: str, raw: object, message: str) -> None:
    with pytest.raises(ExerciseFormatError, match=message):
        parse_exercise(exercise_id, raw)


def test_load_orders_by_topic_then_natural_id(tmp_path: Path) -> None:
    for name, topic in (("1.10", "Celownik"), ("1.9", "Celownik"), ("2.1", "biernik")):
        (tmp_path / f"{name}.json").write_text(json.dumps(_raw(topic=topic)), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored")

    assert [exercise.id for exercise in load_exercises(tmp_path)] == ["2.1", "1.9", "1.10"]


def test_load_names_the_bad_file(tmp_path: Path) -> None:
    (tmp_path / "ok.json").write_text(json.dumps(_raw()), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")

    with pytest.raises(ExerciseFormatError, match="broken.json: not valid JSON"):
        load_exercises(tmp_path)


def test_load_needs_a_directory(tmp_path: Path) -> None:
    with pytest.raises(ExerciseFormatError, match="not a directory"):
        load_exercises(tmp_path / "missing")


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Czas przeszły czasowników zakończonych na -ąć", "czas-przeszly-czasownikow-zakonczonych-na-ac"),
        ("Mianownik, Biernik l.mn r. niemęskoos", "mianownik-biernik-l.mn-r.-niemeskoos"),
        ("Wołacz", "wolacz"),
    ],
)
def test_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug


def test_load_skips_hidden_files(tmp_path: Path) -> None:
    (tmp_path / "ok.json").write_text(json.dumps(_raw()), encoding="utf-8")
    (tmp_path / ".import-batch.json").write_text('{"batch_id": "x"}', encoding="utf-8")
    assert [exercise.id for exercise in load_exercises(tmp_path)] == ["ok"]
