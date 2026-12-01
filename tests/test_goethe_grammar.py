"""The Goethe headword grammar parser (scripts/goethe/grammar.py): pure string work, no PDF needed."""

from __future__ import annotations

import pytest

from scripts.goethe.grammar import parse_headword, plural_form


@pytest.mark.parametrize(
    ("headword", "lemma", "article", "plural"),
    [
        ("das Angebot, -e", "Angebot", "das", "die Angebote"),
        ("die Angst, “-e", "Angst", "die", "die Ängste"),  # B1's misprinted umlaut mark
        ("der Apfel, -Ä", "Apfel", "der", "die Äpfel"),  # Start Deutsch 1 notation
        ("der Zug, -ü, e", "Zug", "der", "die Züge"),
        ("das Einkaufszentrum, -en", "Einkaufszentrum", "das", "die Einkaufszentren"),
        ("das Girokonto, -en", "Girokonto", "das", "die Girokonten"),
        ("die Fliege, - n", "Fliege", "die", "die Fliegen"),
        ("das Lexikon, -Lexika", "Lexikon", "das", "die Lexika"),
        ("das Abonnement, -s/-e", "Abonnement", "das", "die Abonnements / die Abonnemente"),
        ("der Bekannte, -n die Bekannte, -n", "Bekannte", "der/die", "die Bekannten"),
        ("Hausaufgabe, -n", "Hausaufgabe", None, "die Hausaufgaben"),  # word-group list: no article
    ],
)
def test_nouns(headword: str, lemma: str, article: str | None, plural: str) -> None:
    grammar = parse_headword(headword)

    assert (grammar.pos, grammar.lemma, grammar.article, grammar.plural) == ("noun", lemma, article, plural)


def test_noun_with_feminine_pair_and_number_notes() -> None:
    chef = parse_headword("der Chef, -s /die Chefin,-nen")
    assert (chef.plural, chef.feminine_pair) == ("die Chefs", "die Chefin, -nen")
    assert parse_headword("die Geschwister (pl.)").number == "plural_only"
    assert parse_headword("der Dank (Sg.)").number == "singular_only"


def test_regional_label_is_kept_apart() -> None:
    grammar = parse_headword("das Abitur (D) → A, CH: Matura")

    assert (grammar.lemma, grammar.regional) == ("Abitur", "(D) → A, CH: Matura")


@pytest.mark.parametrize(
    ("headword", "lemma", "present", "past", "perfekt", "separable", "reflexive"),
    [
        ("abfahren, fährt ab, fuhr ab, ist abgefahren", "abfahren", "fährt ab", "fuhr ab", "ist abgefahren",
         True, False),
        ("ärgern (sich), ärgert, hat geärgert", "ärgern", "ärgert", None, "hat geärgert", False, True),
        ("sich ereignen, ereignet sich, ereignete sich, hat sich ereignet", "ereignen", "ereignet sich",
         "ereignete sich", "hat sich ereignet", False, True),
    ],
)  # fmt: skip
def test_verbs(
    headword: str, lemma: str, present: str, past: str | None, perfekt: str, separable: bool, reflexive: bool
) -> None:
    grammar = parse_headword(headword)

    assert grammar.pos == "verb"
    assert (grammar.lemma, grammar.present_3sg, grammar.praeteritum, grammar.perfekt) == (lemma, present, past, perfekt)
    assert (grammar.separable, grammar.reflexive) == (separable, reflexive)
    assert grammar.issues == []


def test_a1_verbs_without_forms_are_not_flagged() -> None:
    assert parse_headword("(sich) anziehen").issues == []


def test_unreadable_headwords_are_flagged_not_guessed() -> None:
    assert parse_headword("der, die, das").issues
    assert parse_headword("mit (+ mitbringen/-kommen/-machen/Fahren").lemma == "mit"


def test_plural_form_umlauts_the_stem_vowel() -> None:
    assert plural_form("Haus", "¨-er") == "Häuser"
    assert plural_form("Bruder", "¨-") == "Brüder"
    assert plural_form("Tisch", "-e") == "Tische"
    assert plural_form("Lehrer", "-") == "Lehrer"
    assert plural_form("Foo", "xyz") is None
