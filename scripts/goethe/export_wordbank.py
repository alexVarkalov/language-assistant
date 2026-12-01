"""
Turn the Goethe build (data/goethe/goethe.jsonl, one record per sense) into a wordbank file the bot loads:
one card per word, grouped into books "Goethe A1/A2/B1" → themes → batches of at most 30 words.

    uv run python -m scripts.goethe.export_wordbank [--out data/ru_de_goethe.json]

Two German words with the same Russian side would share one card (cards are keyed by the Russian
side), so colliding Russian sides are made unique by an LLM first (disambiguate.py; cached).

Then deploy the file next to the RU-DE bot's topic dictionary (scp, like the other wordbank JSON: it is
derived from copyrighted lists and stays out of git) and list both in WORDBANK_PATH:

    WORDBANK_PATH=data/ru_de_dictionary.json,data/ru_de_goethe.json

Card sides: the foreign side is the word as a learner should say it ("der Apfel", "sich ärgern"); the
Russian side holds the main equivalent of each sense, at most three ("но; однако"). The back of the card
gets the grammar (plural or verb forms), one example with its translation and any regional note.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from scripts.goethe.disambiguate import Resolver, collisions, llm_resolver, make_unique
from scripts.goethe.topics import TOPICS

LEVELS = ("A1", "A2", "B1")
BATCH = 30
MAX_RU = 3
MAX_EXAMPLE_CHARS = 140
TOPIC_NUMBER_BASE = {"A1": 10001, "A2": 20001, "B1": 30001}  # far from the topic dictionary's 1..N
# Russian sides fixed by hand, by word ref: applied before disambiguation, so they win over its numbered fallback.
RU_OVERRIDES = {
    "goethe:Verzeihung": "прошу прощения",  # collided with die Entschuldigung ("извините; простите")
}


def foreign_side(record: dict) -> str:
    lemma = record["lemma"]
    if record["pos"] == "noun" and record["article"] and record["number"] != "plural_only":
        return f"{record['article']} {lemma}"
    if record["pos"] == "noun" and record["number"] == "plural_only":
        return f"die {lemma}"
    if record["pos"] == "verb" and record["reflexive"]:
        return f"sich {lemma}"
    return lemma


def russian_side(senses: list[dict]) -> str:
    """The first equivalent of each sense; a one-sense word may show two."""
    picks: list[str] = []
    per_sense = 2 if len(senses) == 1 else 1
    for sense in senses:
        for ru in sense["ru"][:per_sense]:
            if ru.strip() and ru.strip().lower() not in {p.lower() for p in picks}:
                picks.append(ru.strip())
    return "; ".join(picks[:MAX_RU])


def grammar_line(record: dict) -> str | None:
    if record["pos"] == "noun":
        if record["number"] == "singular_only":
            return "только ед. ч."
        if record["number"] == "plural_only":
            return "только мн. ч."
        return record["plural"]
    if record["pos"] == "verb":
        forms = [record[k].rstrip(" .") for k in ("present_3sg", "praeteritum", "perfekt") if record[k]]
        return " · ".join(forms) or None
    return None


def pick_example(senses: list[dict], lemma: str) -> dict | None:
    """A short example from the first sense that has one, preferring one that shows the word itself."""
    stem = re.sub(r"[^\wäöüß]", "", lemma.lower())[:4]
    for sense in senses:
        usable = [e for e in sense["examples"] if e.get("ru") and len(e["de"]) <= MAX_EXAMPLE_CHARS]
        if usable:
            usable.sort(key=lambda e: (stem not in e["de"].lower(), len(e["de"])))
            return usable[0]
    return None


def word_entry(senses: list[dict]) -> dict:
    first = senses[0]
    example = pick_example(senses, first["lemma"])
    details = {
        "article": first["article"] if first["pos"] == "noun" else None,
        "grammar": grammar_line(first),
        # A dialogue line printed with a leading dash ("- Der Donner kam ...") reads better without it.
        "example": example["de"].lstrip("-– ") if example else None,
        "example_translation": example["ru"].lstrip("-– ") if example else None,
        "regional": first["regional"],
        "level": first["level"],
    }
    return {
        "ru": russian_side(senses),
        "foreign": foreign_side(first),
        "details": {k: v for k, v in details.items() if v},
        "ref": first["id"].rsplit(":", 1)[0],
    }


def export(records: list[dict], resolve: Resolver | None = None) -> dict:
    """`resolve` makes colliding Russian sides unique (see disambiguate.py); None leaves them as they are."""
    by_word: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_word[record["id"].rsplit(":", 1)[0]].append(record)
    books = []
    for level in LEVELS:
        number = TOPIC_NUMBER_BASE[level]
        by_topic: dict[str, list[list[dict]]] = defaultdict(list)
        for senses in by_word.values():
            senses.sort(key=lambda r: r["sense_no"])
            if senses[0]["level"] == level and any(s["ru"] for s in senses):
                by_topic[senses[0]["topic"] or "function_words"].append(senses)
        sections = []
        for topic_key, title in TOPICS.items():
            words = by_topic.get(topic_key)
            if not words:
                continue
            # Word-group members (months, weekdays, colours) stay together, the rest alphabetically.
            words.sort(key=lambda s: (s[0]["word_group"] or "~", s[0]["lemma"].lower()))
            batches = max(1, math.ceil(len(words) / BATCH))
            size = math.ceil(len(words) / batches)
            topics = []
            for index in range(batches):
                chunk = words[index * size : (index + 1) * size]
                topics.append(
                    {
                        "number": number,
                        "title": title if batches == 1 else f"{title} {index + 1}/{batches}",
                        "words": [word_entry(senses) for senses in chunk],
                    }
                )
                number += 1
            sections.append({"title": f"{title} ({len(words)})", "topics": topics})
        books.append({"title": f"Goethe {level}", "sections": sections})
    for word in (w for book in books for section in book["sections"] for t in section["topics"] for w in t["words"]):
        word["ru"] = RU_OVERRIDES.get(word["ref"], word["ru"])
    if resolve is not None:
        words = [w for book in books for section in book["sections"] for t in section["topics"] for w in t["words"]]
        changed = make_unique(words, resolve)
        print(f"made {changed} Russian sides unique; {len(collisions(words))} collisions left")
    return {"books": books}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", default="data/goethe/goethe.jsonl")
    parser.add_argument("--out", default="data/ru_de_goethe.json")
    parser.add_argument("--no-llm", action="store_true", help="leave colliding Russian sides as they are")
    args = parser.parse_args()
    records = [json.loads(line) for line in Path(args.src).read_text().splitlines() if line.strip()]
    resolve = None
    if not args.no_llm:
        from scripts.goethe.translate import LlmClient, load_env  # noqa: PLC0415 — only when the LLM is used

        load_env()
        resolve = llm_resolver(LlmClient())
    data = export(records, resolve)
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=1))
    for book in data["books"]:
        words = sum(len(t["words"]) for s in book["sections"] for t in s["topics"])
        topics = sum(len(s["topics"]) for s in book["sections"])
        print(f"{book['title']}: {len(book['sections'])} themes, {topics} batches, {words} words")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
