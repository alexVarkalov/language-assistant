"""
Build the Goethe A1/A2/B1 wordbank dataset: PDFs → parsed entries → Wiktionary check → DeepL example
translations → LLM-picked Russian equivalents per sense → data/goethe/goethe.{jsonl,sqlite} + report.md.

    uv run --extra wordbank python -m scripts.goethe.build              # everything
    uv run --extra wordbank python -m scripts.goethe.build --sample 50  # pilot on 50 random lemmas
    uv run --extra wordbank python -m scripts.goethe.build --no-llm     # parse + Wiktionary + DeepL only

Idempotent: DeepL, LLM and Wiktionary results are cached under data/ (see translate.py, kaikki.py), so
a rerun only pays for what is new. Reads keys from the repo's .env. Output and caches stay in the
gitignored data/ directory: the word lists are copyrighted.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from pathlib import Path

from scripts.goethe.grammar import Grammar, parse_headword
from scripts.goethe.kaikki import GENDER_ARTICLE, load_subset
from scripts.goethe.parse import PDF_FILES, RawSense, normalize, parse_alphabetical, verbatim, zone_text
from scripts.goethe.topics import TOPICS
from scripts.goethe.translate import BudgetExceededError, DeeplCache, LlmClient
from scripts.goethe.wortgruppen import parse_wortgruppen

DATA = Path("data/goethe")
LEVELS = ("A1", "A2", "B1")
CONFIDENCE_REVIEW = 0.7
CONFIDENCE_NO_CANDIDATES = 0.85

POS_VALUES = ("noun", "verb", "adj", "adv", "prep", "conj", "pron", "num", "article", "particle", "interj", "phrase")
KAIKKI_POS = {"noun": "noun", "name": "noun", "verb": "verb", "adj": "adj", "adv": "adv", "prep": "prep",
              "conj": "conj", "pron": "pron", "num": "num", "article": "article", "det": "article",
              "particle": "particle", "intj": "interj", "phrase": "phrase"}  # fmt: skip


@dataclass
class Source:
    """One appearance of a word in one list."""

    level: str
    page: int
    kind: str  # "list" (alphabetical, with examples) or "group" (Wortgruppen)
    headword: str
    grammar: Grammar
    senses: list[RawSense]
    group: str | None = None
    verbatim_ok: bool = True


@dataclass
class Word:
    key: str
    sources: list[Source]
    grammar: Grammar = None  # type: ignore[assignment]
    filled_from_wiktionary: list[str] = field(default_factory=list)
    mismatches: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    senses: list[dict] = field(default_factory=list)  # [{"sense_no", "examples": [de, ...]}]
    other_examples: list[str] = field(default_factory=list)
    wiktionary: list[dict] = field(default_factory=list)

    @property
    def level(self) -> str:
        return min(s.level for s in self.sources)


# --- 1. parse -----------------------------------------------------------------------------------------


def _key(grammar: Grammar) -> str:
    return grammar.lemma


def collect() -> dict[str, Word]:
    words: dict[str, Word] = {}
    for level in LEVELS:
        path = DATA / PDF_FILES[level]
        reference = zone_text(path, level)

        def page_ref(page: int, zone: str, reference=reference) -> str:
            return reference.get(page, {}).get(zone, "") + " " + reference.get(page + 1, {}).get(zone, "")

        for entry in parse_alphabetical(path, level):
            grammar = parse_headword(entry.headword)
            ok = all(verbatim(line, page_ref(entry.page, "head")) for line in entry.head_lines) and all(
                verbatim(example, page_ref(entry.page, "example")) for example in entry.examples
            )
            source = Source(level, entry.page, "list", entry.headword, grammar, entry.senses, verbatim_ok=ok)
            words.setdefault(_key(grammar), Word(_key(grammar), [])).sources.append(source)
        page_text: dict[int, str] = {}
        import pdfplumber  # noqa: PLC0415

        with pdfplumber.open(path) as pdf:
            for item in parse_wortgruppen(path, level):
                if item.page not in page_text:
                    text = pdf.pages[item.page - 1].extract_text(x_tolerance=1.5) or ""
                    page_text[item.page] = normalize(text) + " ¦ " + normalize(text, join_hyphens=False)
                grammar = parse_headword(item.headword)
                ok = all(verbatim(line, page_text[item.page]) for line in item.lines)
                source = Source(level, item.page, "group", item.headword, grammar, [], item.group, ok)
                words.setdefault(_key(grammar), Word(_key(grammar), [])).sources.append(source)
    for word in words.values():
        _merge(word)
    return words


def _completeness(grammar: Grammar) -> int:
    fields = (grammar.article, grammar.plural, grammar.present_3sg, grammar.praeteritum, grammar.perfekt)
    return sum(value is not None for value in fields) + (grammar.number is not None)


def _merge(word: Word) -> None:
    listed = [s for s in word.sources if s.kind == "list"] or word.sources
    # Grammar from the most complete appearance (B1 prints the Präteritum, A1 no verb forms at all).
    best = max(listed, key=lambda s: (_completeness(s.grammar), s.level))
    word.grammar = Grammar(
        **{**asdict(best.grammar), "notes": list(best.grammar.notes), "issues": list(best.grammar.issues)}
    )
    if best.grammar.feminine_pair is None:
        word.grammar.feminine_pair = next((s.grammar.feminine_pair for s in listed if s.grammar.feminine_pair), None)
    if word.grammar.regional is None:
        word.grammar.regional = next((s.grammar.regional for s in listed if s.grammar.regional), None)
    # Senses from the level that describes the word in most detail; other levels' examples are assigned to
    # those senses later by the LLM.
    by_level: dict[str, list[Source]] = defaultdict(list)
    for source in word.sources:
        if source.kind == "list":
            by_level[source.level].append(source)
    if by_level:
        sense_level = max(
            by_level,
            key=lambda lv: (
                sum(len(s.senses) for s in by_level[lv]),
                sum(len(s.senses and s.senses[0].examples) for s in by_level[lv]),
                lv,
            ),
        )
        number = 0
        for source in by_level[sense_level]:
            for sense in source.senses:
                number += 1
                word.senses.append({"sense_no": number, "examples": list(dict.fromkeys(sense.examples))})
    else:
        word.senses.append({"sense_no": 1, "examples": []})
    seen = {e for s in word.senses for e in s["examples"]}
    for source in word.sources:
        for sense in source.senses:
            for example in sense.examples:
                if example not in seen:
                    seen.add(example)
                    word.other_examples.append(example)
    for source in word.sources:
        if not source.verbatim_ok:
            word.review.append(f"not verbatim in the PDF ({source.level} p.{source.page})")
    word.review.extend(word.grammar.issues)
    for example in [e for s in word.senses for e in s["examples"]] + word.other_examples:
        if re.search(r"[a-zäöüß]{3}[A-ZÄÖÜ][a-zäöüß]", example) and not re.search(r"\b(?:Mc|iP|eB|YouT)", example):
            word.review.append("example text has missing spaces (PDF)")
            break


# --- 2. Wiktionary ------------------------------------------------------------------------------------


def _articles(grammar: Grammar) -> set[str]:
    return set((grammar.article or "").split("/")) - {""}


def apply_wiktionary(words: dict[str, Word]) -> None:
    lookups = {w.grammar.lemma for w in words.values()}
    subset = load_subset(lookups)
    for word in words.values():
        grammar = word.grammar
        records = subset.get(grammar.lemma, [])
        if grammar.pos == "noun":
            records = [r for r in records if r["pos"] in ("noun", "name")] or records
        elif grammar.pos == "verb":
            records = [r for r in records if r["pos"] == "verb"] or records
        word.wiktionary = records
        if not records:
            word.review.append("not in Wiktionary")
            continue
        if grammar.pos == "noun":
            wiki_articles = {a for r in records for a in r["articles"]} | {
                GENDER_ARTICLE[g] for r in records for g in r["genders"]
            }
            ours = _articles(grammar)
            # A plural-only noun's "die" is the plural article, not a gender ("die Medien" vs das Medium).
            # Wiktionary files nominalised adjectives under the feminine ("Bekannte", f) and the masculine
            # separately ("Bekannter"), so "der/die" agrees with a lone "die".
            adjectival = ours == {"der", "die"} and "die" in wiki_articles
            if (
                ours
                and wiki_articles
                and not ours <= wiki_articles
                and grammar.number != "plural_only"
                and not adjectival
            ):
                word.mismatches.append(
                    f"article: Goethe {grammar.article}, Wiktionary {'/'.join(sorted(wiki_articles))}"
                )
            if not ours and len(wiki_articles) == 1:
                grammar.article = next(iter(wiki_articles))
                word.filled_from_wiktionary.append("article")
                if "no article" in word.review:
                    word.review.remove("no article")
            # Wiktionary lists declension variants too: "Bekannte, die Bekannten, keine Bekannten"
            wiki_plurals = {re.sub(r"^(?:die|keine)\s+", "", p) for r in records for p in r["plurals"]}
            if grammar.plural and wiki_plurals and grammar.number is None:
                ours_pl = {p.removeprefix("die ") for p in grammar.plural.split(" / ")}
                if not ours_pl & wiki_plurals:
                    word.mismatches.append(
                        f"plural: Goethe {grammar.plural}, Wiktionary {', '.join(sorted(wiki_plurals))}"
                    )
            if grammar.plural is None and grammar.number is None and wiki_plurals:
                # The first nominative plural of the first entry; later ones are variants ("Donners").
                first_plural = next(re.sub(r"^(?:die|keine)\s+", "", p) for r in records for p in r["plurals"])
                grammar.plural = f"die {first_plural}"
                word.filled_from_wiktionary.append("plural")
        verb = next((r["verb"] for r in records if r["pos"] == "verb" and r["verb"]), None)
        if verb and (grammar.pos == "verb" or all(r["pos"] == "verb" for r in records)):
            if grammar.present_3sg is None and verb.get("present_3sg"):
                grammar.present_3sg = verb["present_3sg"]
                word.filled_from_wiktionary.append("present_3sg")
            if grammar.praeteritum is None and verb.get("past"):
                grammar.praeteritum = verb["past"]
                word.filled_from_wiktionary.append("praeteritum")
            if grammar.perfekt is None and verb.get("participle") and verb.get("aux"):
                grammar.perfekt = "/".join(dict.fromkeys(verb["aux"])) + " " + verb["participle"]
                word.filled_from_wiktionary.append("perfekt")
            if grammar.separable is None and grammar.present_3sg:
                grammar.separable = len([t for t in grammar.present_3sg.split() if t != "sich"]) > 1
        if word.mismatches:
            word.review.extend(f"Wiktionary mismatch: {m}" for m in word.mismatches)


# --- 3. DeepL + LLM -----------------------------------------------------------------------------------

SYSTEM = f"""You are a German–Russian lexicographer preparing flashcards for a Russian speaker learning \
German at levels A1–B1 (the official Goethe-Zertifikat word lists).

You get one German headword: its senses from the Goethe list with example sentences (each with a \
machine translation into Russian), examples from other levels, and German Wiktionary entries with \
Russian translation candidates per Wiktionary sense.

For every Goethe sense give 1–3 Russian equivalents a learner should memorise for exactly that sense, as \
it is used in its examples:
- Prefer a Wiktionary candidate when it fits the sense; otherwise give your own. Most common, neutral \
equivalent first; no rare, bookish or archaic words.
- Nouns: Russian nominative singular (plural if the German word is plural-only). Verbs: infinitive; an \
aspect pair written "делать/сделать" counts as one equivalent. Adjectives: masculine full form. Function \
words, particles and set phrases: the rendering that fits the examples.
- Equivalents are bare words or short phrases, no explanations. A short Russian clarification (at most \
five words, e.g. "о времени") may go in "note"; otherwise "".
- confidence (0–1): how sure you are the equivalents are right and natural for this sense. Use < 0.7 if \
the sense is unclear, the examples contradict each other, or no good Russian equivalent exists.
- A sense without examples: use the headword and Wiktionary to choose the most basic meaning.

Also give:
- "pos": one of {", ".join(POS_VALUES)}.
- "topic": the one key from this list that fits the word as a whole: {", ".join(TOPICS)}.
- "other_examples": for each item of other_examples, the sense_no it illustrates, or null.

Answer with JSON only, no prose:
{{"pos": "...", "topic": "...", "senses": [{{"sense_no": 1, "ru": ["..."], "note": "", "confidence": 0.9}}], \
"other_examples": [{{"id": "x1", "sense_no": 1}}]}}"""


def _prompt(word: Word, deepl: DeeplCache) -> str:
    grammar = word.grammar
    payload = {
        "headword": next((s.headword for s in word.sources if s.kind == "list"), word.sources[0].headword),
        "lemma": grammar.lemma,
        "pos_from_list": grammar.pos if grammar.pos != "other" else None,
        "article": grammar.article,
        "reflexive": grammar.reflexive or None,
        "level": word.level,
        "word_group": next((s.group for s in word.sources if s.group), None),
        "senses": [
            {"sense_no": s["sense_no"], "examples": [{"de": e, "ru": deepl.get(e)} for e in s["examples"]]}
            for s in word.senses
        ],
        "other_examples": [{"id": f"x{i + 1}", "de": e, "ru": deepl.get(e)} for i, e in enumerate(word.other_examples)],
        "wiktionary": [
            {
                "pos": r["pos"],
                "senses": [
                    {
                        "index": s["index"],
                        "gloss": s["gloss"][:160],
                        "ru": [t["word"] for t in r["ru"] if t["index"] == s["index"]][:6],
                    }
                    for s in r["senses"][:10]
                ],
                "ru_without_sense": [t["word"] for t in r["ru"] if not t["index"]][:6],
            }
            for r in word.wiktionary[:3]
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def _validate(answer: dict, word: Word) -> list[str]:
    problems = []
    got = {s.get("sense_no") for s in answer.get("senses", [])}
    want = {s["sense_no"] for s in word.senses}
    if got != want:
        problems.append(f"LLM senses {sorted(got, key=str)} ≠ {sorted(want)}")
    for sense in answer.get("senses", []):
        ru = sense.get("ru") or []
        if not (1 <= len(ru) <= 3) or not all(isinstance(r, str) and r.strip() for r in ru):
            problems.append(f"LLM sense {sense.get('sense_no')}: bad ru {ru!r}")
    if answer.get("pos") not in POS_VALUES:
        problems.append(f"LLM pos {answer.get('pos')!r}")
    if answer.get("topic") not in TOPICS:
        problems.append(f"LLM topic {answer.get('topic')!r}")
    return problems


def _max_tokens(word: Word) -> int:
    """A ceiling sized to the answer (~100 tokens per sense), not a flat 1500: batch cost is estimated from it."""
    return 250 + 120 * len(word.senses) + 15 * len(word.other_examples)


def run_llm(
    words: list[Word], deepl: DeeplCache, llm: LlmClient, workers: int = 8, *, batch: bool = False
) -> dict[str, dict]:
    answers: dict[str, dict] = {}
    todo = []
    for word in words:
        prompt = _prompt(word, deepl)
        hit = llm.cached(SYSTEM, prompt)
        if hit is not None:
            answers[word.key] = hit
        else:
            todo.append((word, prompt))
    print(f"LLM: {len(answers)} cached, {len(todo)} to ask ({llm.provider}: {llm.model})")
    if batch and todo:
        print(f"  recovered {llm.recover_batches()} answers from finished batches")
        llm.run_batch([(SYSTEM, prompt, _max_tokens(word)) for word, prompt in todo])
        still = []
        for word, prompt in todo:
            hit = llm.cached(SYSTEM, prompt)
            if hit is not None:
                answers[word.key] = hit
            else:
                still.append((word, prompt))
        print(f"  {len(todo) - len(still)} answered by the batch, {len(still)} left for direct calls")
        todo = still
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(llm.ask, SYSTEM, prompt): word for word, prompt in todo}
        for done, future in enumerate(as_completed(futures), 1):
            word = futures[future]
            try:
                answers[word.key] = future.result()
            except BudgetExceededError as error:
                print(f"  stop: {error}")
                for other in futures:
                    other.cancel()
                break
            except Exception as error:  # noqa: BLE001 — one bad answer must not stop the build
                print(f"  {word.key}: {type(error).__name__}: {error}")
            if done % 50 == 0:
                print(f"  {done}/{len(todo)}  spent ${llm.spent:.3f}")
    return answers


# --- 4. records ---------------------------------------------------------------------------------------


def records_for(word: Word, answer: dict | None, deepl: DeeplCache) -> list[dict]:
    grammar = word.grammar
    review = list(dict.fromkeys(word.review))
    if answer is None:
        review.append("no LLM answer")
        answer = {}
    else:
        review.extend(_validate(answer, word))
    assigned: dict[int, list[str]] = defaultdict(list)
    for item in answer.get("other_examples") or []:
        try:
            index = int(str(item.get("id", "x0"))[1:]) - 1
        except ValueError:
            continue
        if 0 <= index < len(word.other_examples) and item.get("sense_no") is not None:
            assigned[item["sense_no"]].append(word.other_examples[index])
    llm_senses = {s.get("sense_no"): s for s in answer.get("senses") or []}
    has_candidates = any(r["ru"] for r in word.wiktionary)
    pos = grammar.pos if grammar.pos in ("noun", "verb") else answer.get("pos") or grammar.pos
    out = []
    for sense in word.senses:
        llm_sense = llm_senses.get(sense["sense_no"], {})
        confidence = float(llm_sense.get("confidence") or 0.0)
        sense_review = list(review)
        if answer and confidence < CONFIDENCE_REVIEW:
            sense_review.append(f"low LLM confidence {confidence:.2f}")
        # Without Wiktionary candidates the LLM chose freely; worth a look only if it was not sure.
        if not has_candidates and confidence < CONFIDENCE_NO_CANDIDATES:
            sense_review.append("no Wiktionary candidates")
        examples = sense["examples"] + assigned.get(sense["sense_no"], [])
        out.append(
            {
                "id": f"goethe:{word.key}:{sense['sense_no']}",
                "lemma": grammar.lemma,
                "headword": next((s.headword for s in word.sources if s.kind == "list"), word.sources[0].headword),
                "pos": pos,
                "article": grammar.article,
                "plural": grammar.plural,
                "number": grammar.number,
                "feminine_pair": grammar.feminine_pair,
                "present_3sg": grammar.present_3sg,
                "praeteritum": grammar.praeteritum,
                "perfekt": grammar.perfekt,
                "separable": grammar.separable,
                "reflexive": grammar.reflexive,
                "regional": grammar.regional,
                "notes": grammar.notes,
                "level": word.level,
                "levels": sorted({s.level for s in word.sources}),
                "sense_no": sense["sense_no"],
                "sense_count": len(word.senses),
                "examples": [{"de": e, "ru": deepl.get(e)} for e in examples],
                "ru": llm_sense.get("ru") or [],
                "ru_note": llm_sense.get("note") or "",
                "topic": answer.get("topic"),
                "word_group": next((s.group for s in word.sources if s.group), None),
                "source_pages": sorted({f"{s.level}:{s.page}" for s in word.sources}),
                "filled_from_wiktionary": word.filled_from_wiktionary,
                "confidence": round(confidence, 2),
                "needs_review": bool(sense_review),
                "review_reasons": list(dict.fromkeys(sense_review)),
            }
        )
    return out


def write_outputs(records: list[dict], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "goethe.jsonl").open("w") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    db_path = out_dir / "goethe.sqlite"
    db_path.unlink(missing_ok=True)
    with sqlite3.connect(db_path) as db:
        columns = list(records[0]) if records else []
        db.execute(f"CREATE TABLE senses ({', '.join(f'{c} TEXT' for c in columns)})")
        db.executemany(
            f"INSERT INTO senses VALUES ({', '.join('?' for _ in columns)})",
            [
                [
                    json.dumps(r[c], ensure_ascii=False) if isinstance(r[c], (list, dict, bool)) else r[c]
                    for c in columns
                ]
                for r in records
            ],
        )


def write_report(words: dict[str, Word], records: list[dict], out: Path, sample_seed: int = 7) -> str:
    lines = ["# Goethe A1/A2/B1 wordbank build report", ""]
    by_level = Counter(r["level"] for r in records)
    lemmas_by_level = Counter(w.level for w in words.values())
    lines += ["## Counts", "", "| level | lemmas | sense records |", "|---|---|---|"]
    lines += [f"| {lv} | {lemmas_by_level[lv]} | {by_level[lv]} |" for lv in LEVELS]
    lines += [
        "",
        "By part of speech (sense records): "
        + ", ".join(f"{p} {n}" for p, n in Counter(r["pos"] for r in records).most_common()),
        "",
    ]
    lines += [
        "By topic (lemmas): "
        + ", ".join(f"{t} {n}" for t, n in Counter(r["topic"] for r in records if r["sense_no"] == 1).most_common()),
        "",
    ]
    failures = [(w.key, s.level, s.page, s.headword) for w in words.values() for s in w.sources if not s.verbatim_ok]
    lines += (
        [f"## Verbatim failures ({len(failures)})", ""]
        + [f"- {k} ({lv} p.{p}): `{h}`" for k, lv, p, h in failures]
        + [""]
    )
    mismatches = [(w.key, m) for w in words.values() for m in w.mismatches]
    lines += [f"## Wiktionary mismatches ({len(mismatches)})", ""] + [f"- {k}: {m}" for k, m in mismatches] + [""]
    review = [r for r in records if r["needs_review"]]
    share = len(review) / len(records) if records else 0
    reasons = Counter(re.sub(r"\d.*", "…", reason) for r in review for reason in r["review_reasons"])
    lines += [f"## needs_review: {len(review)} of {len(records)} ({share:.0%})", ""]
    lines += [f"- {reason}: {n}" for reason, n in reasons.most_common()] + [""]
    filled = Counter(f for w in words.values() for f in w.filled_from_wiktionary)
    lines += ["Filled from Wiktionary: " + ", ".join(f"{f} {n}" for f, n in filled.most_common()), ""]
    lines += ["## 30 random records", ""]
    for record in random.Random(sample_seed).sample(records, min(30, len(records))):
        grammar = " · ".join(
            str(record[k]) for k in ("article", "plural", "present_3sg", "praeteritum", "perfekt") if record[k]
        )
        example = record["examples"][0] if record["examples"] else {"de": "—", "ru": ""}
        flag = " ⚠ " + "; ".join(record["review_reasons"]) if record["needs_review"] else ""
        lines.append(
            f"- **{record['lemma']}** [{record['level']}, {record['pos']}, {record['topic']}] "
            f"{record['sense_no']}/{record['sense_count']}: {', '.join(record['ru'])}"
            f"{' (' + record['ru_note'] + ')' if record['ru_note'] else ''} — conf {record['confidence']}  \n"
            f"  {grammar}  \n  _{example['de']}_ — {example['ru']}{flag}"
        )
    text = "\n".join(lines) + "\n"
    out.write_text(text)
    return text


def _load_env() -> None:
    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, _, value = line.partition("=")
                os.environ.setdefault(name.strip(), value.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", type=int, help="only N random lemmas (a pilot)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--batch", action="store_true", help="OpenRouter Batch API: ~half price, slower")
    args = parser.parse_args()
    _load_env()

    words = collect()
    print(f"parsed: {len(words)} lemmas, {sum(len(w.sources) for w in words.values())} appearances")
    apply_wiktionary(words)
    selected = list(words.values())
    if args.sample:
        selected = random.Random(args.seed).sample(selected, args.sample)
    deepl = DeeplCache(os.environ["DEEPL_API_KEY"], os.environ.get("DEEPL_PLAN", "free"))
    texts = [e for w in selected for e in [x for s in w.senses for x in s["examples"]] + w.other_examples]
    missing = deepl.missing(texts)
    print(f"DeepL: {len(set(texts))} examples, {len(missing)} new ({sum(len(t) for t in missing)} chars)")
    deepl.translate_all(texts)
    answers: dict[str, dict] = {}
    if not args.no_llm:
        llm = LlmClient()
        answers = run_llm(selected, deepl, llm, workers=args.workers, batch=args.batch)
        if llm.calls:
            print(
                f"LLM: {llm.calls} calls, {llm.input_tokens} in / {llm.output_tokens} out tokens, "
                f"${llm.spent:.4f} (≈ ${llm.spent / llm.calls:.5f} per lemma)"
            )
    records = [r for w in selected for r in records_for(w, answers.get(w.key), deepl)]
    out_dir = DATA / ("pilot" if args.sample else "")
    write_outputs(records, out_dir)
    report = write_report({w.key: w for w in selected}, records, out_dir / "report.md")
    print(f"wrote {len(records)} records to {out_dir}/goethe.jsonl and .sqlite; report: {out_dir}/report.md")
    print(report[:1500])


if __name__ == "__main__":
    main()
