"""
Parse the official Goethe-Zertifikat A1 / A2 / B1 word lists (PDF) into structured entries.

Dev-only (needs the `wordbank` extra: pdfplumber). The PDFs and anything derived from them are
copyrighted: they live under the gitignored `data/` and are never committed.

The three PDFs have different layouts, so each level has a `Layout` with its column geometry (measured
from the files, see `LAYOUTS`). Text is read by coordinates, never as a flowed text stream, because
A2/B1 put two dictionary columns side by side and flowed extraction interleaves them.

Within a column every word is classified by its x position: left of `example_x` it belongs to the
headword zone, right of it to the example zone. Entries are then formed per level:

- A1 (Start Deutsch 1, one column) and A2 top-align a headword with its first example, so an entry
  starts at every headword line that does not continue the previous one (verb forms wrap after a comma).
- B1 centres the headword vertically on its examples (the headword can start *below* the first example
  line), but separates entries by a blank gap twice the line spacing, so entries are vertical blocks.

The result is raw-but-structured (`RawEntry`): headword text, regional note, and senses with their
example sentences, plus the page. Grammar is parsed from the headword by `grammar.py`.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

LINE_TOLERANCE = 2.5  # words whose tops differ by less than this are on one line
# Tighter than pdfplumber's default (3): a headword can run up to a sense number with almost no gap
# ("das Angebot, -e" + "1."), and the default glues the two into one word across the zone boundary.
X_TOLERANCE = 1.5


@dataclass(frozen=True)
class Column:
    x_min: float
    x_max: float
    example_x: float  # words starting at or right of this are examples


@dataclass(frozen=True)
class Layout:
    level: str
    pages: tuple[int, int]  # first and last page (1-based, inclusive) of the alphabetical list
    columns: tuple[Column, ...]
    entry_mode: str  # "headword" (A1/A2: top-aligned) or "block" (B1: gap-separated)
    block_gap: float = 16.0
    top: float = 75.0  # running header above, page number below
    bottom: float = 800.0


# Start Deutsch 1 (the adult A1 exam). Its left margin carries a rotated "Alphabetische Wortliste" label
# and a print-shop slug, so the column starts right of them.
LAYOUTS = {
    "A1": Layout("A1", (9, 27), (Column(140, 590, 236),), "headword", top=105, bottom=795),
    "A2": Layout("A2", (8, 31), (Column(30, 297, 100), Column(297, 590, 370)), "headword", top=105),
    "B1": Layout("B1", (16, 102), (Column(30, 300, 128), Column(300, 590, 405)), "block", top=75),
}

PDF_FILES = {
    "A1": "A1_SD1_Wortliste_02.pdf",
    "A2": "Goethe-Zertifikat_A2_Wortliste.pdf",
    "B1": "Goethe-Zertifikat_B1_Wortliste.pdf",
}

SENSE_RE = re.compile(r"^(\d+)\.\s+")
LETTER_HEADING_RE = re.compile(r"^[A-ZÄÖÜa-zäöü]$")  # SD1 prints some in lower case
SENTENCE_END_RE = re.compile(r"[.!?…:)\"“”]$")
# A1 separates alternative examples on one line with "/" after the sentence end: "kaufen./Bitte ein ..."
ALTERNATIVE_SPLIT_RE = re.compile(r"(?<=[.!?])\s*/\s*")


@dataclass
class Row:
    y: float
    head: list[dict] = field(default_factory=list)
    example: list[dict] = field(default_factory=list)

    @property
    def head_text(self) -> str:
        return " ".join(w["text"] for w in sorted(self.head, key=lambda w: w["x0"]))

    @property
    def example_text(self) -> str:
        return " ".join(w["text"] for w in sorted(self.example, key=lambda w: w["x0"]))


@dataclass
class RawSense:
    number: int | None
    examples: list[str]


@dataclass
class RawEntry:
    level: str
    page: int
    column: int
    headword: str  # all headword-zone lines joined ("abfahren, fährt ab, fuhr ab, ist abgefahren")
    head_lines: list[str]
    senses: list[RawSense]

    @property
    def examples(self) -> list[str]:
        return [example for sense in self.senses for example in sense.examples]


def _rows(words: list[dict], column: Column) -> list[Row]:
    rows: list[Row] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if not (column.x_min <= word["x0"] < column.x_max):
            continue
        if rows and abs(rows[-1].y - word["top"]) < LINE_TOLERANCE:
            row = rows[-1]
        else:
            row = Row(y=word["top"])
            rows.append(row)
        (row.head if word["x0"] < column.example_x else row.example).append(word)
    return rows


def join_lines(lines: list[str]) -> str:
    """Join wrapped lines: a trailing hyphen inside a word is dropped ("Aben-" + "teuer…")."""
    text = ""
    for line in lines:
        line = line.strip()
        if not text:
            text = line
        elif (
            re.search(r"[a-zäöüß]-$", text)
            and re.match(r"[a-zäöüß]", line)
            and not re.match(r"(und|oder|bzw\.|sowie)\b", line)
        ):
            text = text[:-1] + line
        elif text.endswith(" -") or text.endswith(" –"):
            text += " " + line  # a dash, not a hyphen: "… ist? –" + "Ja, …"
        elif text.endswith("-") or text.endswith("/"):
            text += line
        else:
            text += " " + line
    return re.sub(r"\s+", " ", text).strip()


def _senses(example_lines: list[str]) -> list[RawSense]:
    """Group example lines into numbered senses, then into sentences."""
    groups: list[tuple[int | None, list[str]]] = []
    for line in example_lines:
        match = SENSE_RE.match(line)
        if match:
            groups.append((int(match.group(1)), [line[match.end() :]]))
        elif groups:
            groups[-1][1].append(line)
        else:
            groups.append((None, [line]))
    senses = []
    for number, lines in groups:
        sentences: list[str] = []
        buffer: list[str] = []
        for line in lines:
            buffer.append(line)
            if SENTENCE_END_RE.search(line.strip()):
                sentences.append(join_lines(buffer))
                buffer = []
        if buffer:
            sentences.append(join_lines(buffer))
        split = [part.strip() for s in sentences for part in ALTERNATIVE_SPLIT_RE.split(s) if part.strip()]
        senses.append(RawSense(number, split))
    return senses


ARTICLE_RE = r"(?:der|die|das|der/die|die/der|r|e|s)"


def _is_head_continuation(previous: str, line: str) -> bool:
    """Does this headword-zone line continue the previous one? (A1/A2, where entries start at headwords.)"""
    previous = previous.rstrip()
    return (
        previous.endswith((",", ":", "→", "/"))
        # a compound broken at the line end: "das Einkaufs-" + "zentrum, -en" (but not "ander-" + "anfangen")
        or (re.match(rf"^{ARTICLE_RE}\s", previous) is not None and re.search(r"[a-zäöüß]-$", previous) is not None)
        or re.fullmatch(ARTICLE_RE, previous) is not None  # "der/die" + "Bekannte, -n"
        # "(Sg.)", "(hat wollen als Modalverb)"; but "(sich) anmelden" is a new A1 headword
        # (A2's "entschuldigen" + "(sich)," is a continuation)
        or (
            line.startswith(("(", "→", "D,", "A,", "CH", "D:", "A:"))
            and re.match(r"^\(sich\)\s+[a-zäöü]", line) is None
            and re.match(r"^\([a-zäöü]+\)[a-zäöü]", line) is None  # "(ab)fliegen, ...": an A2 headword
        )
        or previous.count("(") > previous.count(")")  # "mit (+ mitbringen/" + "-nehmen/-spielen)"
        or re.match(r"^(hat|ist|war|wurde)\b", line) is not None
        or (re.match(r"^(ist|hat|war)\b", previous) is not None and line in ("gewesen", "worden"))
        # the feminine form on its own line: "der Partner, -" + "die Partnerin, -nen"
        or (previous.startswith("der ") and re.match(r"^die \S+in, -nen", line) is not None)
        # ... or a nominalised adjective: "der Bekannte, -n" + "die Bekannte, -n"
        or (
            previous.startswith("der ")
            and line.startswith("die ")
            and len(previous.split()) > 1
            and len(line.split()) > 1
            and line.split()[1].rstrip(",") == previous.split()[1].rstrip(",")
        )
    )


VERB_FORM_TAIL = {"hat", "ist", "es", "wird", "wurde", "war", "sich", "geht"}


def _common_prefix(a: str, b: str) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))


def _block_continuation(previous: str, line: str) -> bool:
    """
    B1 only (a block is split at new headwords, so wrapped headwords must be recognised):
    verb forms wrapped anywhere ("lernen, lernt, lernte, hat" + "gelernt", "trans-" + "portiert"),
    regional variants ("der Briefträger, → CH: ..." + "Pöstler"), and masculine/feminine pairs whose
    feminine is not an -in form ("der Cousin, -s" + "die Cousine, -n", "der Fachmann" + "die Fachfrau").
    """
    previous = previous.rstrip()
    words = previous.split()
    if re.search(r"[a-zäöüß]-$", previous) and re.match(rf"^(?!{ARTICLE_RE}\s)[a-zäöüß]", line):
        return True
    if "," in previous and words and words[-1] in VERB_FORM_TAIL and re.match(r"[a-zäöüß]", line):
        return True
    # A verb's forms run on until the Perfekt is printed: "absagen, sagt ab, sagte" + "ab, hat abgesagt"
    perfekt_done = re.search(r"\b(?:hat|ist)(?:/(?:hat|ist))?\s+\S", previous) is not None
    verb_head = re.match(rf"^(?!{ARTICLE_RE}\s)(?:\([^)]*\)\s*)?[a-zäöüß]", previous) is not None
    if verb_head and "," in previous and not perfekt_done and re.match(r"[a-zäöüß]", line):
        return True
    if (line.startswith("sich") and "," in previous or line.startswith("lassen")) and re.match(
        rf"^(?!{ARTICLE_RE}\s)[a-zäöüß]", previous
    ):
        return True
    if re.search(r"(?:^|[\s/])(?:der|die|das)$", previous):  # "die Ehefrau, -en/der" + "Ehemann, ¨-er"
        return True
    if previous.endswith(", -") and re.match(r"^[a-z]{1,3}\b", line):  # "-" + "n (CH) → Kellner"
        return True
    if line.startswith("/"):
        return True
    # A regional variant wrapped onto the next line ("der Briefträger, → CH: ..." + "Pöstler"): the variant
    # is a capitalised noun or a region label; a lower-case word there is the next headword ("früh").
    if re.search(r"→|\b(?:D|A|CH):", previous) and (
        previous.endswith(("→", ":", ",", ";", "/")) or re.match(r"^(?:[A-ZÄÖÜ][a-zäöüß]|D\b|A\b|CH\b|\()", line)
    ):
        return not re.match(rf"^{ARTICLE_RE}\s", line)
    if previous.startswith("der ") and line.startswith("die ") and len(words) > 1 and len(line.split()) > 1:
        return _common_prefix(words[1].rstrip(","), line.split()[1].rstrip(",")) >= 4
    return False


def _split_block(group: list[Row]) -> list[list[Row]]:
    """
    B1 separates entries by a blank gap, but packs them line on line where the column is full
    ("das Telefon, -e" directly above "der Teller, -"). Split a block at every headword line that starts a
    new word, and give each row to the headword nearest to it (headwords sit beside their examples).
    """
    starts: list[int] = []
    last_head = ""
    for index, row in enumerate(group):
        head = row.head_text
        if not head:
            continue
        if not starts or not (_is_head_continuation(last_head, head) or _block_continuation(last_head, head)):
            starts.append(index)
        last_head = head
    if len(starts) <= 1:
        return [group]
    spans = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(group)
        heads = [r for r in group[start:end] if r.head_text]
        spans.append((heads[0].y, heads[-1].y))
    # Where B1 packs entries line on line it top-aligns them (no room to centre), so a word's examples
    # start at its headword line: aim each cut just above the next headword.
    midpoints = [spans[k + 1][0] - 5 for k in range(len(spans) - 1)]
    # Headword lines belong to their own word. Example lines are cut into consecutive runs, one per word,
    # only where a sentence has ended and no numbered sense is being continued; each cut is the allowed
    # one nearest that target.
    parts: list[list[Row]] = [[] for _ in starts]
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(group)
        parts[n].extend(Row(r.y, head=r.head) for r in group[start:end] if r.head)
    examples = [Row(r.y, example=r.example) for r in group if r.example]

    def allowed(index: int) -> bool:
        if index in (0, len(examples)):
            return True
        number = SENSE_RE.match(examples[index].example_text)
        if number is not None and number.group(1) == "1":
            return True  # a first sense starts a word, even after an example printed without a full stop
        if not SENTENCE_END_RE.search(examples[index - 1].example_text.strip()):
            return False
        return number is None

    cuts: list[int] = []
    for midpoint in midpoints:
        low = cuts[-1] if cuts else 0
        candidates = [i for i in range(low, len(examples) + 1) if allowed(i)]

        def gap_y(i: int) -> float:
            if i == 0:
                return examples[0].y - 1 if examples else 0.0
            if i == len(examples):
                return examples[-1].y + 1
            return (examples[i - 1].y + examples[i].y) / 2

        cuts.append(min(candidates, key=lambda i: abs(gap_y(i) - midpoint)))
    bounds = [0, *cuts, len(examples)]
    for n in range(len(parts)):
        parts[n].extend(examples[bounds[n] : bounds[n + 1]])
        parts[n].sort(key=lambda r: r.y)
    return [part for part in parts if part]


def _entries_from_rows(
    rows: list[Row], layout: Layout, page: int, column: int, carried_head: str = ""
) -> list[RawEntry]:
    """`carried_head`: the last headword line of the previous column, which this column may continue."""
    rows = [r for r in rows if not (LETTER_HEADING_RE.match(r.head_text) and not r.example)]
    groups: list[list[Row]] = []
    if layout.entry_mode == "block":
        for row in rows:
            if groups and row.y - groups[-1][-1].y <= layout.block_gap:
                groups[-1].append(row)
            else:
                groups.append([row])
        groups = [part for group in groups for part in _split_block(group)]
    else:
        last_head = carried_head
        for row in rows:
            head = row.head_text
            continues = bool(last_head) and _is_head_continuation(last_head, head)
            starts_entry = bool(head) and not continues
            if starts_entry or not groups:
                groups.append([row])
            else:
                groups[-1].append(row)
            if head:
                last_head = head
    entries = []
    for index, group in enumerate(groups):
        head_lines = [r.head_text for r in group if r.head_text]
        example_lines = [r.example_text for r in group if r.example_text]
        if index == 0 and carried_head and head_lines and _is_head_continuation(carried_head, head_lines[0]):
            # The previous column's last entry goes on here ("anbieten, bietet an," | "hat angeboten").
            entries.append(RawEntry(layout.level, page, column, "", head_lines, _senses(example_lines)))
            continue
        if len(head_lines) == 1 and re.fullmatch(r"[A-ZÄÖÜ]{4,}", head_lines[0]):
            continue  # a section heading set in the headword column: "ALPHABETISCHER" / "WORTSCHATZ"
        if not head_lines:
            # Examples at the top of a column that continue the previous column's/page's entry.
            entries.append(RawEntry(layout.level, page, column, "", [], _senses(example_lines)))
            continue
        entries.append(RawEntry(layout.level, page, column, join_head(head_lines), head_lines, _senses(example_lines)))
    return entries


def _borrow_family_examples(entries: list[RawEntry]) -> None:
    """
    A2 sometimes lists a derived noun right under its verb with the shared example placed beside the
    verb ("ankommen … Auf diesem Fahrplan steht nur die Ankunft der Züge." / "die Ankunft, -¨e" with no
    example of its own). Move an example that contains the bare noun from the previous entry to it.
    """
    for previous, entry in itertools.pairwise(entries):
        if entry.examples or not entry.headword:
            continue
        match = re.match(r"^(?:der|die|das|r|e|s)\s+([A-ZÄÖÜ][\wäöüß-]+)", entry.headword)
        if not match:
            continue
        noun = match.group(1)
        for sense in previous.senses:
            for example in list(sense.examples):
                if re.search(rf"\b{re.escape(noun)}", example) and len(previous.examples) > 1:
                    sense.examples.remove(example)
                    entry.senses = [RawSense(None, [example])]
                    break
            if entry.examples:
                break


def join_head(lines: list[str]) -> str:
    """Join headword lines; a compound wrapped with a hyphen is rejoined ("das Einkaufs-" + "zentrum")."""
    return join_lines(lines)


def parse_alphabetical(path: Path, level: str) -> list[RawEntry]:
    layout = LAYOUTS[level]
    entries: list[RawEntry] = []
    with pdfplumber.open(path) as pdf:
        first, last = layout.pages
        for page_no in range(first, last + 1):
            page = pdf.pages[page_no - 1]
            words = [
                w
                for w in page.extract_words(x_tolerance=X_TOLERANCE, extra_attrs=["fontname"])
                if layout.top < w["top"] < layout.bottom and w["x0"] >= 30
            ]
            for index, column in enumerate(layout.columns):
                carried = entries[-1].head_lines[-1] if entries and layout.entry_mode == "headword" else ""
                for entry in _entries_from_rows(_rows(words, column), layout, page_no, index, carried):
                    if not entry.headword and entries:
                        # Carry-over: the previous entry continues at the top of this column.
                        previous = entries[-1]
                        if entry.head_lines:
                            previous.head_lines.extend(entry.head_lines)
                            previous.headword = join_head(previous.head_lines)
                        senses = list(entry.senses)
                        # Unnumbered examples carried over continue the last unnumbered sense.
                        if (
                            senses
                            and senses[0].number is None
                            and previous.senses
                            and previous.senses[-1].number is None
                        ):
                            previous.senses[-1].examples.extend(senses.pop(0).examples)
                        previous.senses.extend(senses)
                    elif entry.headword:
                        entries.append(entry)
    _borrow_family_examples(entries)
    return entries


def zone_text(path: Path, level: str) -> dict[int, dict[str, str]]:
    """
    Independent reference text for the verbatim check: each page's headword and example zones cropped
    and extracted by pdfplumber's own text flow, whitespace collapsed and line-break hyphens removed.
    """
    layout = LAYOUTS[level]
    out: dict[int, dict[str, str]] = {}
    with pdfplumber.open(path) as pdf:
        first, last = layout.pages
        for page_no in range(first, last + 1):
            page = pdf.pages[page_no - 1]
            zones = {"head": [], "example": []}
            for column in layout.columns:
                # Headwords can run past the example line, so they are checked against whole column lines.
                box = page.within_bbox((column.x_min, layout.top, min(column.x_max, page.width), layout.bottom))
                zones["head"].append(box.extract_text(x_tolerance=X_TOLERANCE) or "")
                for zone, (x0, x1) in (("example", (column.example_x, column.x_max)),):
                    # within_bbox keeps only characters wholly inside: a headword running past the zone
                    # line must not leak its last letter into the example text.
                    box = page.within_bbox((x0, layout.top, min(x1, page.width), layout.bottom))
                    zones[zone].append(box.extract_text(x_tolerance=X_TOLERANCE) or "")
            # Both with and without joined hyphens: "Aben-/teuer" is one word, but "ander-" (a headword) is not.
            out[page_no] = {
                zone: normalize("\n".join(parts)) + " ¦ " + normalize("\n".join(parts), join_hyphens=False)
                for zone, parts in zones.items()
            }
    return out


def normalize(text: str, *, join_hyphens: bool = True) -> str:
    if join_hyphens:
        text = re.sub(r"([a-zäöüß])-\n([a-zäöüß])", r"\1\2", text)
    text = re.sub(r"-\n(?=[A-ZÄÖÜ])", "-", text)  # "James-Bond-" + "Film": a real hyphen, no space
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"/ ", "/", text).strip()


def _without_fragments(text: str) -> str:
    # The tail of a long headword can sit wholly inside the example zone ("bekannt," leaves "t" and ","),
    # so isolated one-character tokens are not evidence either way.
    return " ".join(token for token in text.split(" ") if len(token) > 1 or token in "–-")


def verbatim(fragment: str, reference: str) -> bool:
    """Is the fragment in the reference text? Spacing after '/' and line-break hyphens don't count."""
    return _without_fragments(normalize(fragment)) in _without_fragments(reference)
