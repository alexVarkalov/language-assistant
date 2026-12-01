"""
The "Wortgruppen" pages in front of each alphabetical list: words grouped by theme (months, colours,
countries, school subjects, jobs, ...) with no example sentences.

The pages are free-form: one to four columns, bold group titles, items that wrap, numbers written as
"1 = eins". The parser is therefore generic and conservative:

- every line is cut into segments at wide gaps; a bold segment is a group title, anything else an item;
- an item belongs to the nearest title above it whose left edge is at or left of the item's;
- wrapped items ("Luxemburgerin, -" + "nen", "…/Realschule/" + "Gesamtschule/…") are rejoined;
- items are split into words at "/", "=" and at commas that do not introduce a plural ("Tag, -e");
- anything with digits, explanations ("z. B. …", "usw.") and groups that are not vocabulary
  (abbreviations, exam instructions, numbers, clock times, dates, measures) are dropped.

Each word keeps the text exactly as printed, so the verbatim check applies to it as to the alphabetical
list. Articles are *not* copied from one alternative to the next ("die Grundschule/Mittelschule"): the
article of a bare noun comes from Wiktionary instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from scripts.goethe.parse import LINE_TOLERANCE, X_TOLERANCE, join_lines

WORTGRUPPEN_PAGES = {"A1": (6, 8), "A2": (5, 7), "B1": (8, 15)}
MIN_X = {"A1": 140.0, "A2": 40.0, "B1": 40.0}  # left margin: rotated labels and print slugs
TOP, BOTTOM = 80.0, 790.0
SEGMENT_GAP = 12.0
SKIP_GROUP_RE = re.compile(
    r"abkürzung|anweisungssprache|uhrzeit|datum|währung|maße|masse|schulnoten|wortgruppe|wortliste|"
    r"zertifikat|wortschatz|^\d+$",
    re.IGNORECASE,
)
SKIP_ITEM_RE = re.compile(r"\bz\. ?B\.|usw\.|siehe|Angabe der|^Land, Bewohner")
PLURAL_START_RE = re.compile(r"^[-–¨“”]")
BARE_ARTICLE_RE = re.compile(r"^(?:der|die|das|ein|eine)$")
SECTION_NO_RE = re.compile(r"^\d+(?:\.\d+)*$")


@dataclass
class GroupWord:
    level: str
    page: int
    group: str  # the bold title, e.g. "Monate", "1.11 TIERE"
    headword: str  # as printed: "Hausaufgabe, -n", "der Norden"
    lines: list[str]  # the printed line(s) of the item it came from, for the verbatim check


@dataclass
class _Segment:
    top: float
    x0: float
    text: str
    bold: bool


def _segments(page, min_x: float) -> list[_Segment]:
    words = [
        w
        for w in page.extract_words(x_tolerance=X_TOLERANCE, extra_attrs=["fontname"])
        if w["x0"] >= min_x and TOP < w["top"] < BOTTOM
    ]
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0]["top"] - word["top"]) < LINE_TOLERANCE:
            lines[-1].append(word)
        else:
            lines.append([word])
    segments = []
    for line in lines:
        line.sort(key=lambda w: w["x0"])
        current = [line[0]]
        for word in line[1:]:
            if word["x0"] - current[-1]["x1"] > SEGMENT_GAP:
                segments.append(current)
                current = [word]
            else:
                current.append(word)
        segments.append(current)
    out: list[_Segment] = []
    for seg in segments:
        segment = _Segment(
            top=seg[0]["top"],
            x0=seg[0]["x0"],
            text=" ".join(w["text"] for w in seg),
            bold=all("Bold" in w["fontname"] for w in seg),
        )
        previous = out[-1] if out else None
        if previous and previous.bold and segment.bold:
            same_line = abs(previous.top - segment.top) < LINE_TOLERANCE
            if same_line and SECTION_NO_RE.match(previous.text):  # B1: "1.11" + "TIERE"
                previous.text += " " + segment.text
                continue
        # A title wrapped onto a second bold line in its column: "Anweisungssprache" + "zur Prüfung"
        above = [s for s in out if s.bold and abs(s.x0 - segment.x0) < 3 and 0 < segment.top - s.top < 16]
        if segment.bold and above:
            above[-1].text += " " + segment.text
            continue
        out.append(segment)
    return out


def _split_item(text: str) -> list[str]:
    """'der Frühling/das Frühjahr' → two words; 'Tag, -e' stays one; '1 = eins' → 'eins'."""
    text = re.sub(r"^[^:]{0,30}:\s+", "", text)  # "Sekundarstufe I: die Realschule, ..."
    parts: list[str] = []
    for side in re.split(r"=|;", text):
        alternatives: list[str] = []
        for alternative in re.split(r"\s*/\s*(?![-–¨])", side):
            if alternatives and BARE_ARTICLE_RE.match(alternatives[-1]):
                alternatives[-1] += "/" + alternative  # "der/die Deutsche, -n" is one noun
            else:
                alternatives.append(alternative)
        for alternative in alternatives:
            if re.search(r",\s*(?:hat|ist)\s", alternative):  # verb forms: "googeln, googelt, ..., hat gegoogelt"
                parts.append(alternative.strip(" ,"))
                continue
            pieces: list[str] = []
            tokens = re.split(r"(,\s*)", alternative)  # keep the separators: the text stays as printed
            for index in range(0, len(tokens), 2):
                piece = tokens[index]
                if pieces and (PLURAL_START_RE.match(piece) or piece == ""):
                    pieces[-1] += tokens[index - 1] + piece  # a plural spec belongs to the noun before it
                else:
                    pieces.append(piece)
            parts.extend(p.strip(" ,") for p in pieces)
    return [p for p in parts if p and not re.search(r"\d", p) and len(p.split()) <= 5 and p != "usw."]


def _wraps(previous: str, line: str) -> bool:
    """Is `line` the rest of the item above it? ("Krankenschwes-" + "ter, -n", "Luxemburgerin, -" + "nen")"""
    if previous.endswith(("/", ",")):
        return True
    # A word broken at the line end, but not a prefix list ("hell-, dunkel-" above "blau").
    if re.search(r"[A-Za-zäöüß]-$", previous) and "," not in previous.rsplit("/", 1)[-1]:
        return re.match(r"[a-zäöüß]", line) is not None
    # A plural ending split after its dash; a bare "-" plural followed by a new word ("cool") is not a wrap.
    return re.search(r",\s*-$", previous) is not None and re.fullmatch(r"n|en|nen|e|er|s|se", line) is not None


def parse_wortgruppen(path: Path, level: str) -> list[GroupWord]:
    first, last = WORTGRUPPEN_PAGES[level]
    out: list[GroupWord] = []
    with pdfplumber.open(path) as pdf:
        for page_no in range(first, last + 1):
            segments = _segments(pdf.pages[page_no - 1], MIN_X[level])
            titles = [s for s in segments if s.bold]
            items: list[list] = []  # [title, item, its printed lines]
            last_in_column: dict[int, list] = {}
            for seg in segments:
                if seg.bold:
                    continue
                above = [t for t in titles if t.top < seg.top and t.x0 <= seg.x0 + 5]
                if not above:
                    continue
                # The title of this item's own column if it has one, else the latest title to its left
                # (B1 titles span several columns).
                own = [t for t in above if abs(t.x0 - seg.x0) <= 8]
                title = max(own or above, key=lambda t: (t.top, t.x0))
                previous = last_in_column.get(round(seg.x0))
                if previous is not None and previous[0] is title and _wraps(previous[1].text, seg.text):
                    previous[1] = _Segment(
                        previous[1].top, previous[1].x0, join_lines([previous[1].text, seg.text]), False
                    )
                    previous[2].append(seg.text)
                    continue
                item = [title, seg, [seg.text]]
                items.append(item)
                last_in_column[round(seg.x0)] = item
            for title, item, lines in items:
                group = re.sub(r"\s+", " ", title.text).strip()
                if SKIP_GROUP_RE.search(group) or SKIP_ITEM_RE.search(item.text):
                    continue
                out.extend(GroupWord(level, page_no, group, word, lines) for word in _split_item(item.text))
    return out
