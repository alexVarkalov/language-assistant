"""Parse a T&P Books "Русско-<язык> тематический словарь. 9000 слов" PDF into wordbank JSON.

Dev-only tool for the books whose third column is a transliteration in a private font (the RU-EN and
RU-DE editions); the RU-PL edition prints IPA in brackets and has its own parser,
`parse_ru_pl_dictionary.py`. Requires `pdftotext` (poppler) on PATH.

The source PDF and the generated JSON are both copyrighted/derived content and must never be committed
to this public repo (see .gitignore) — regenerate locally and deploy the JSON file directly to the
target host instead.

Output is the wordbank format `vocab_bot/wordbank.py` loads: [{title, topics: [{number, title,
words: [{ru, foreign}]}]}]. Sections are the book's lower-case sub-headings ("город",
"основные понятия | часть 1"), the same granularity the RU-PL wordbank uses.

Usage:
    python scripts/parse_tp_dictionary.py <lang> <source.pdf> <output.json> [--debug]

`<lang>` is the foreign language: `en` or `de`. For `de`, the book's gender marks become articles
("Stadt (f)" → "die Stadt"), which is what a learner has to memorise anyway. `--debug` prints the
body lines that were not recognised, to check nothing is lost after a layout change.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

BODY_START_MARKER = "ОСНОВНЫЕ ПОНЯТИЯ"
LANGS = ("en", "de")

TOPIC_RE = re.compile(r"^(\d+)\.\s+(\S.*?)$")
FOOTER_RE = re.compile(r"^T&P Books\.")
PAGE_NUM_ONLY_RE = re.compile(r"^\d+$")
COLUMN_GAP_RE = re.compile(r"\s{2,}")
CYRILLIC_RE = re.compile(r"[а-яёА-ЯЁ]")
# Sub-heading: a single lower-case Cyrillic phrase with no column gap ("город", "работа | бизнес | часть 1").
SUBHEADING_RE = re.compile(r"^[а-яё][а-яё ,.|0-9-]*$")
# A top-level heading in capitals ("ЧЕЛОВЕК | СРЕДА ОБИТАНИЯ"): structure only, not a menu level.
CAPS_HEADING_RE = re.compile(r"^[А-ЯЁ][А-ЯЁ ,.|0-9-]*$")

# A line starting this far in is the foreign column wrapping on its own ("ausgehenden" / "Nachrichten").
WRAPPED_FOREIGN_MIN_INDENT = 10

GERMAN_ARTICLES = {"m": "der", "f": "die", "n": "das", "pl": "die"}
GERMAN_GENDER_RE = re.compile(r"^(?P<word>[^()-][^()]*?)\s*\((?P<gender>m|f|n|pl)\)$")

# The books occasionally print a Cyrillic look-alike inside a foreign word ("to take а sleeping pill").
CYRILLIC_LOOKALIKES = str.maketrans("аеорсухАВЕКМНОРСТХ", "aeopcyxABEKMHOPCTX")


def german_with_article(text: str) -> str:
    """
    'Stadt (f)' → 'die Stadt', each part of 'Fass (n), Tonne (f)' alike; plurals keep their mark
    ('die Verkehrsregeln (pl)'). Phrases ('Schlafmittel (n) nehmen') and suffixes ('-in (f)') stay as printed.
    """
    parts = []
    for part in text.split(", "):
        match = GERMAN_GENDER_RE.match(part)
        if match is None:
            parts.append(part)
            continue
        gender = match.group("gender")
        suffix = " (pl)" if gender == "pl" else ""
        parts.append(f"{GERMAN_ARTICLES[gender]} {match.group('word')}{suffix}")
    return ", ".join(parts)


def fix_lookalikes(foreign: str) -> str:
    return foreign.translate(CYRILLIC_LOOKALIKES) if re.search(r"[a-zA-Z]", foreign) else foreign


def parse_dictionary_text(text: str, lang: str, unparsed: list[str] | None = None) -> list[dict]:
    """Parse `pdftotext -layout` output. Lines that are none of the known shapes go to `unparsed`."""
    raw_lines = [line.lstrip("\x0c").rstrip() for line in text.splitlines()]

    starts = [i for i, line in enumerate(raw_lines) if line.strip() == BODY_START_MARKER]
    if not starts:
        msg = f"could not find body start marker {BODY_START_MARKER!r}"
        raise ValueError(msg)
    raw_body = [line for line in raw_lines[starts[-1] :] if line.strip()]
    body = [line.strip() for line in raw_body]

    sections: list[dict] = []
    current_topic: dict | None = None
    pending_foreign: list[str] = []  # the entry whose foreign column may still wrap

    def finish_entry() -> None:
        if pending_foreign:
            word = current_topic["words"][-1] if current_topic and current_topic["words"] else None
            foreign = fix_lookalikes(pending_foreign[0])
            if word is not None:
                word["foreign"] = german_with_article(foreign) if lang == "de" else foreign
            pending_foreign.clear()

    for index, line in enumerate(body):
        # Page furniture first: a page number is indented like a wrapped foreign column.
        if FOOTER_RE.match(line) or PAGE_NUM_ONLY_RE.match(line):
            continue
        indent = len(raw_body[index]) - len(raw_body[index].lstrip())
        columns = COLUMN_GAP_RE.split(line)
        if pending_foreign and indent >= WRAPPED_FOREIGN_MIN_INDENT and not CYRILLIC_RE.search(columns[0]):
            pending_foreign[0] += f" {columns[0]}"
            continue
        finish_entry()

        if FOOTER_RE.match(line) or PAGE_NUM_ONLY_RE.match(line) or CAPS_HEADING_RE.match(line):
            continue

        next_line = body[index + 1] if index + 1 < len(body) else ""
        if SUBHEADING_RE.match(line) and TOPIC_RE.match(next_line):
            sections.append({"title": line, "topics": []})
            current_topic = None
            continue

        topic_match = TOPIC_RE.match(line)
        if topic_match and sections and not COLUMN_GAP_RE.search(line):
            current_topic = {"number": int(topic_match.group(1)), "title": topic_match.group(2), "words": []}
            sections[-1]["topics"].append(current_topic)
            continue

        if current_topic is not None and len(columns) >= 2:  # noqa: PLR2004 — ru + foreign, transliteration optional
            current_topic["words"].append({"ru": columns[0], "foreign": columns[1]})
            pending_foreign.append(columns[1])
            continue

        # A long Russian phrase wraps onto a line of its own ("правила дорожного" / "движения").
        if current_topic is not None and current_topic["words"] and CYRILLIC_RE.search(line):
            current_topic["words"][-1]["ru"] += f" {line}"
            continue

        if unparsed is not None:
            unparsed.append(line)

    finish_entry()
    return [section for section in sections if section["topics"]]


def _extract_pdf_text(pdf_path: str) -> str:
    result = subprocess.run(["pdftotext", "-layout", pdf_path, "-"], capture_output=True, text=True, check=True)
    return result.stdout


def main() -> None:
    args = [arg for arg in sys.argv[1:] if arg != "--debug"]
    if len(args) != 3 or args[0] not in LANGS:  # noqa: PLR2004
        print(f"Usage: {sys.argv[0]} <{'|'.join(LANGS)}> <source.pdf> <output.json> [--debug]", file=sys.stderr)
        raise SystemExit(2)

    lang, pdf_path, output_path = args
    unparsed: list[str] = []
    sections = parse_dictionary_text(_extract_pdf_text(pdf_path), lang, unparsed)

    topic_count = sum(len(s["topics"]) for s in sections)
    word_count = sum(len(t["words"]) for s in sections for t in s["topics"])
    print(f"Parsed {len(sections)} sections, {topic_count} topics, {word_count} words.")
    print(f"{len(unparsed)} body lines not recognised" + ("" if "--debug" in sys.argv else " (--debug lists them)"))
    if "--debug" in sys.argv:
        for line in unparsed:
            print(f"  ? {line}")

    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(sections, handle, ensure_ascii=False, indent=1)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
