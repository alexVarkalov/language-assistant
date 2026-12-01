"""
Grammar from a Goethe word-list headword: article, plural, verb forms, regional labels.

Pure string work on the headword exactly as printed (`RawEntry.headword`), e.g.

    "das Angebot, -e"                                  noun, plural "die Angebote"
    "der Absender, - die Absenderin, -nen"             noun + feminine pair
    "abfahren, fährt ab, fuhr ab, ist abgefahren"      separable verb, B1 forms
    "ärgern (sich), ärgert, hat geärgert"              reflexive verb, A2 forms
    "das Abitur (D) → A, CH: Matura"                   regional label kept separately
    "der Zug, -ü, e"                                   A1 umlaut notation, plural "die Züge"

Anything it cannot read confidently is reported in `issues`, which feeds `needs_review`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ARTICLES = {"der": "der", "die": "die", "das": "das", "r": "der", "e": "die", "s": "das"}
NOUN_RE = re.compile(
    r"^(?P<article>der/die|die/der|der/das|das/der|r/e|e/r|der|die|das|r|e|s)\s+(?P<rest>(?:\([A-ZÄÖÜ][a-zäöüß]*\))?[A-ZÄÖÜ].+)$"
)
ARTICLES.update({"r/e": "der/die", "e/r": "der/die"})
REGION_PAREN_RE = re.compile(r"\((?:D|A|CH)(?:,\s*(?:D|A|CH))*\)")
ARROW_RE = re.compile(r"\s*→\s*(?P<variants>.*)$")
PLURAL_SPEC_RE = re.compile(r"^(?:¨?-[a-zäöüß]*|-¨[a-z]*|-|¨|¨-|[äöü],\s*[a-z]+)(?:/(?:¨?-[a-zäöüß]*))?$")
UMLAUT = {"a": "ä", "o": "ö", "u": "ü", "A": "Ä", "O": "Ö", "U": "Ü"}


@dataclass
class Grammar:
    lemma: str
    pos: str  # "noun" | "verb" | "other" (other is refined from Wiktionary later)
    article: str | None = None
    plural: str | None = None  # full form: "die Angebote"; several joined with " / "
    number: str | None = None  # "singular_only" | "plural_only" | None
    feminine_pair: str | None = None  # "die Absenderin, -nen" (or the masculine: "der Ehemann, ä, er")
    present_3sg: str | None = None
    praeteritum: str | None = None
    perfekt: str | None = None
    separable: bool | None = None
    reflexive: bool = False
    regional: str | None = None  # "(D) → A, CH: Matura"
    notes: list[str] = field(default_factory=list)  # other bracketed remarks: "(von)", "(-thek, -en)"
    issues: list[str] = field(default_factory=list)


def umlauted(word: str) -> str:
    """Umlaut the stressed stem vowel: the last a/o/u/au that is not in an -e- ending (Bruder → Brüder)."""
    for index in range(len(word) - 1, -1, -1):
        char = word[index]
        if char in "aouAOU":
            if char in "uU" and index > 0 and word[index - 1] in "aA":
                return word[: index - 1] + UMLAUT[word[index - 1]] + word[index:]  # Haus → Häus(er)
            return word[:index] + UMLAUT[char] + word[index + 1 :]
    return word


def plural_form(noun: str, spec: str) -> str | None:
    """'Tisch' + '-e' → 'Tische'; 'Ausflug' + '¨-e' → 'Ausflüge'; '-' → unchanged; None if unreadable."""
    spec = spec.strip().replace("-¨", "¨-")  # A2 prints "-¨e" for "¨-e" in places
    umlaut = spec.startswith("¨")
    spec = spec.lstrip("¨")
    if spec in ("", "-"):
        ending = ""
    elif spec.startswith("-"):
        ending = spec[1:]
    else:
        return None
    stem = umlauted(noun) if umlaut else noun
    # Latin-style nouns replace their ending: Zentrum → Zentren, Museum → Museen, Firma → Firmen.
    if ending == "en" and not umlaut:
        for latin in ("um", "a", "o"):  # Zentrum → Zentren, Firma → Firmen, Konto → Konten
            if stem.endswith(latin):
                return stem[: -len(latin)] + "en"
    return stem + ending


def _split_regional(text: str) -> tuple[str, str | None]:
    regional_parts = []
    arrow = ARROW_RE.search(text)
    if arrow:
        regional_parts.append("→ " + arrow.group("variants").strip())
        text = text[: arrow.start()]
    for match in REGION_PAREN_RE.finditer(text):
        regional_parts.insert(0, match.group(0))
    text = REGION_PAREN_RE.sub("", text)
    regional = " ".join(regional_parts) if regional_parts else None
    return re.sub(r"\s+", " ", text).strip(" ,"), regional


def parse_headword(headword: str) -> Grammar:
    text, regional = _split_regional(headword.strip())
    noun = NOUN_RE.match(text)
    # Word-group lists print nouns without an article: "Hausaufgabe, -n", "Bruder, ¨-", "Eltern (Pl.)"
    bare_noun = re.match(r"^[A-ZÄÖÜ][\wäöüß()-]*,\s*(?:[-–¨“]|[A-ZÄÖÜ])", text)
    if noun or bare_noun or re.search(r"\((?:Pl|Sg|pl)\.\)", text) and text[:1].isupper():
        grammar = _parse_noun(noun.group("article") if noun else None, noun.group("rest") if noun else text)
    elif re.search(r",\s*(?:hat|ist)(?:/(?:hat|ist))?\s", text) or re.match(r"^sich\s", text) or "(sich)" in text:
        grammar = _parse_verb(text)
    else:
        lemma, notes = _strip_notes(text)
        grammar = Grammar(lemma=lemma, pos="other", notes=notes)
        if lemma.count("(") != lemma.count(")"):
            # A note running into the example column ("mit (+ mitbringen/-kommen/-machen/Fahren wir …"):
            # keep the word, flag the entry (its first example may have lost a word too).
            grammar.lemma = lemma.split(" (")[0]
            grammar.issues.append("headword note runs into the examples")
        if "," in lemma and not re.match(r"^\w+-?,\s*\w+-", lemma):
            grammar.issues.append("comma in a non-noun, non-verb headword")
    grammar.regional = regional
    return grammar


def _strip_notes(text: str) -> tuple[str, list[str]]:
    notes = re.findall(r"\([^)]*\)", text)
    return re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", " ", text)).strip(" ,"), notes


def _parse_noun(article_raw: str | None, rest: str) -> Grammar:
    # Feminine counterpart printed after the noun: "Absender, - die Absenderin, -nen" / "Europäer (-in)",
    # or after a slash (A2): "Chef, -s /die Chefin,-nen". A slash before anything else is a spelling
    # variant: "Club, -s /Klub, -s".
    feminine = None
    variant = None
    # "die Absenderin, -nen", also misprinted ("die Nachbarin, nen") or not an -in form ("die Cousine, -n")
    pair = re.search(r"[\s/;]+(die\s*[A-ZÄÖÜ][^\s,]*,\s*-?\s*[a-zäöü]*)\s*$", rest)
    # A1 also pairs the other way round: "die Ehefrau, -en/der Ehemann, ä, er"
    pair = pair or re.search(r"\s*/\s*((?:der|die)\s+[A-ZÄÖÜ].*)$", rest)
    if pair:
        feminine = re.sub(r"\s+", " ", pair.group(1).replace(",-", ", -"))
        rest = rest[: pair.start()]
    slash = re.search(r"\s+/\s*(\S.*)$", rest)
    if slash:
        variant = slash.group(1)
        rest = rest[: slash.start()]
    number = None
    if "(Sg.)" in rest:
        number = "singular_only"
    if "(Pl.)" in rest or "(pl.)" in rest:
        number = "plural_only"
    body, notes = _strip_notes(rest.replace("(Sg.)", "").replace("(Pl.)", "").replace("(pl.)", ""))
    in_form = [n for n in notes if re.fullmatch(r"\(-in\)", n)]
    if in_form and feminine is None:
        feminine = "(-in)"
        notes = [n for n in notes if n not in in_form]
    lemma, _, spec = body.partition(",")
    lemma, spec = lemma.strip(), spec.strip().rstrip(";").strip()
    article = ARTICLES.get(article_raw) if article_raw in ARTICLES else article_raw
    # A nominalised adjective printed as a pair ("der Bekannte, -n die Bekannte, -n") is one der/die noun.
    # ("die Kursleiter, -nen" is a misprinted Kursleiterin, not an adjective.)
    if feminine and article == "der" and re.match(rf"^die\s+{re.escape(lemma)},(?!\s*-nen)", feminine):
        article, feminine = "der/die", None
    if variant:
        notes.append(f"variant: {variant}")
    grammar = Grammar(lemma=lemma, pos="noun", article=article, number=number, feminine_pair=feminine, notes=notes)
    if number == "plural_only":
        grammar.plural = f"die {lemma}"
    elif spec:
        spec = (
            spec.replace("–", "-").replace("“", "¨").replace("”", "¨").replace('"', "¨")
        )  # B1 "die Angst, “-e" (a misprinted ¨)
        spec = re.sub(r"-\s+(?=[a-zäöü])", "-", spec)  # "die Fliege, - n"
        spec = re.sub(r"^-([A-ZÄÖÜ])", r"\1", spec)  # "das Lexikon, -Lexika": a full irregular plural
        # A1 writes the umlaut letter: "der Apfel, -Ä" / "der Arzt, -Ä, e" / "der Zug, -ü, e" mean ¨-, ¨-e
        spec = re.sub(r"^-?[äöüÄÖÜ](?:,\s*-?([a-zäöüß]*))?$", r"¨-\1", spec)
        if re.fullmatch(r"[a-z]+", spec):  # A1 "r Anruf, e": the hyphen is missing
            grammar.notes.append(f"plural printed without hyphen: {spec!r}")
            spec = "-" + spec
        # An irregular plural is printed as a word: "das Datum, die Daten", "der Bau, Bauten".
        irregular = re.fullmatch(r"(?:die\s+)?([A-ZÄÖÜ][\wäöüß-]+)", spec)
        forms = [irregular.group(1)] if irregular else [plural_form(lemma, part) for part in spec.split("/")]
        if all(forms):
            grammar.plural = " / ".join(f"die {form}" for form in forms)
        else:
            grammar.issues.append(f"unreadable plural {spec!r}")
    elif number is None:
        # B1 leaves the plural out for nouns mostly used in the singular; Wiktionary fills it in later.
        grammar.notes.append("no plural given")
    if article is None and number != "plural_only":
        grammar.issues.append("no article")
    return grammar


def _parse_verb(text: str) -> Grammar:
    reflexive = "(sich)" in text or text.startswith("sich ")
    text = text.replace("(sich)", "")
    text = re.sub(r"^sich\s+", "", text)
    body, notes = _strip_notes(text)
    parts = [part.strip() for part in body.split(",") if part.strip()]
    lemma, forms = parts[0], parts[1:]
    perfekt = next((f for f in forms if re.match(r"^(hat|ist|hat/ist|ist/hat)\s", f)), None)
    others = [f for f in forms if f != perfekt]
    present = others[0] if others else None
    praeteritum = others[1] if len(others) > 1 else None
    grammar = Grammar(
        lemma=lemma,
        pos="verb",
        present_3sg=present,
        praeteritum=praeteritum,
        perfekt=perfekt,
        reflexive=reflexive,
        notes=notes,
    )
    if present is not None:
        tokens = [t for t in present.split() if t != "sich"]
        grammar.separable = len(tokens) > 1
    if perfekt is None and forms:  # A1 prints no forms at all; that is not a problem
        grammar.issues.append("no Perfekt form")
    if len(others) > 2:
        grammar.issues.append(f"unexpected verb forms {others[2:]!r}")
    return grammar
