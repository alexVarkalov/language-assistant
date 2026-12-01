"""
German Wiktionary (kaikki.org's `de-extract.jsonl.gz`) as a second opinion and a source of Russian candidates.

The dump is ~310 MB compressed and ~1M entries; we only need the few thousand Goethe lemmas. The first
call streams the .gz once and keeps the matching German entries, slimmed down, in a cache file
(`data/kaikki/goethe-subset.json`); later builds read the cache. Asking for words the cache was not built
for triggers one more scan.

Shape of a kept entry (from the kaikki de-extract schema, checked on real records):

    {"word": "Angebot", "pos": "noun", "genders": ["neuter"],
     "plurals": ["Angebote"], "articles": ["das"],
     "verb": {"present_3sg": "bietet an", "past": "bot an", "participle": "angeboten", "aux": ["hat"]},
     "senses": [{"index": "1", "gloss": "...", "tags": [...]}],
     "ru": [{"index": "1", "word": "предложение", "tags": []}]}
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

DUMP = Path("data/kaikki/de-extract.jsonl.gz")
SUBSET = Path("data/kaikki/goethe-subset.json")
GENDER_ARTICLE = {"masculine": "der", "feminine": "die", "neuter": "das"}
# Russian translations with these tags are not useful equivalents for a learner.
SKIP_RU_TAGS = {"archaic", "obsolete", "dated", "rare", "dialectal", "poetic"}


def _slim(record: dict) -> dict:
    forms = record.get("forms") or []
    plurals, articles = [], []
    verb: dict = {}
    for form in forms:
        tags = set(form.get("tags") or [])
        text = form.get("form", "")
        if {"nominative", "plural"} <= tags and text and text not in plurals and text != "—":
            plurals.append(text)
        if {"nominative", "singular"} <= tags and form.get("article") and form["article"] not in articles:
            articles.append(form["article"])
        pronouns = set(form.get("pronouns") or [])
        if "present" in tags and "er" in pronouns and "present_3sg" not in verb:
            verb["present_3sg"] = text
        if "past" in tags and "ich" in pronouns and "past" not in verb:
            verb["past"] = text
        if "participle-2" in tags and "participle" not in verb:
            verb["participle"] = text
        if "auxiliary" in tags and text in ("haben", "sein"):
            verb.setdefault("aux", []).append("hat" if text == "haben" else "ist")
    genders = [tag for tag in record.get("tags") or [] if tag in GENDER_ARTICLE]
    senses = [
        {
            "index": str(s.get("sense_index", "")),
            "gloss": "; ".join(s.get("glosses") or []),
            "tags": s.get("tags") or [],
        }
        for s in record.get("senses") or []
        if s.get("glosses")
    ]
    ru = [
        {"index": str(t.get("sense_index", "")), "word": t["word"], "tags": t.get("tags") or []}
        for t in record.get("translations") or []
        if t.get("lang_code") == "ru" and t.get("word") and not SKIP_RU_TAGS & set(t.get("tags") or [])
    ]
    return {
        "word": record["word"],
        "pos": record.get("pos"),
        "genders": genders,
        "articles": articles,
        "plurals": plurals,
        "verb": verb,
        "senses": senses,
        "ru": ru,
    }


def load_subset(words: set[str], *, dump: Path = DUMP, cache: Path = SUBSET) -> dict[str, list[dict]]:
    """Wiktionary entries for `words` (exact spelling), from the cache or one pass over the dump."""
    if cache.exists():
        cached = json.loads(cache.read_text())
        if words <= set(cached["words"]):
            return {w: cached["entries"].get(w, []) for w in words}
    if not dump.exists():
        msg = f"{dump} is missing: download https://kaikki.org/dictionary/downloads/de/de-extract.jsonl.gz"
        raise FileNotFoundError(msg)
    entries: dict[str, list[dict]] = {}
    with gzip.open(dump, "rt", encoding="utf-8") as handle:
        for line in handle:
            # Cheap pre-filter before parsing JSON: the word is the first key of every record.
            start = line.find('"word": "')
            if start < 0:
                continue
            end = line.find('"', start + 9)
            if line[start + 9 : end] not in words:
                continue
            record = json.loads(line)
            if record.get("lang_code") != "de" or record.get("pos") in ("soft-redirect", "character"):
                continue
            entries.setdefault(record["word"], []).append(_slim(record))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"words": sorted(words), "entries": entries}, ensure_ascii=False))
    return {w: entries.get(w, []) for w in words}
