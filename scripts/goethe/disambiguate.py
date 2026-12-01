"""
Make the Russian side of every Goethe card unique.

Cards are keyed by their Russian side (stored native-first), so two German words with the same Russian
translation would collapse into one card and the second would never be learnt: "дедушка" for both
der Großvater and der Opa, "рука" for die Hand and der Arm. For each such group an LLM writes Russian
prompts that tell the words apart without giving the German away ("рука (кисть)" / "рука (от плеча)",
"дедушка (разг.)"). Answers are cached like every other LLM call of the build (translate.LlmClient).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable

SYSTEM = """You prepare Russian→German flashcards for a Russian speaker. Several German words currently \
have the same Russian prompt, so the learner cannot tell which German word is wanted. Give each German \
word its own Russian prompt:
- Keep the shared Russian word first and add a short clarification in parentheses (at most four Russian \
words), e.g. "рука (кисть)" / "рука (от плеча до кисти)", "дедушка (разг.)", "включать (прибор)"; or use a \
more specific Russian equivalent when there is a natural one.
- Mark regional variants: "(австр.)" for Austria, "(швейц.)" for Switzerland; colloquial words "(разг.)".
- Use only Russian (Cyrillic) — never the German word, its spelling or Latin letters.
- All prompts must be different from each other. At most 60 characters each; if the shared prompt is long, shorten it.
Answer with JSON only: {"<id>": "<Russian prompt>", ...} for every id."""

Resolver = Callable[[str, list[dict]], dict[str, str]]


def collisions(words: list[dict]) -> dict[str, list[dict]]:
    """Russian side → the word entries (from export_wordbank.word_entry) that share it, if more than one."""
    by_ru: dict[str, list[dict]] = defaultdict(list)
    for word in words:
        by_ru[word["ru"]].append(word)
    return {ru: group for ru, group in by_ru.items() if len(group) > 1}


def llm_resolver(llm) -> Resolver:  # noqa: ANN001 — translate.LlmClient; kept loose to avoid importing httpx
    def resolve(shared: str, group: list[dict]) -> dict[str, str]:
        payload = {
            "shared_russian_prompt": shared,
            "words": [
                {
                    "id": word["ref"],
                    "german": word["foreign"],
                    "level": word["details"].get("level"),
                    "regional": word["details"].get("regional"),
                    "example": word["details"].get("example"),
                    "example_ru": word["details"].get("example_translation"),
                }
                for word in group
            ],
        }
        prompt = json.dumps(payload, ensure_ascii=False)
        for attempt in range(3):  # an occasional reply has no JSON in it; failures are not cached, so retry
            try:
                answer = llm.ask(SYSTEM, prompt, max_tokens=800)
                break
            except ValueError:
                if attempt == 2:
                    raise
        return {str(key): str(value).strip() for key, value in answer.items()}

    return resolve


def _usable(prompt: str | None) -> bool:
    return bool(prompt) and not re.search(r"[A-Za-zÄÖÜäöüß]", prompt or "") and len(prompt or "") <= 80


def make_unique(words: list[dict], resolve: Resolver) -> int:
    """Rewrite colliding Russian sides in place; returns how many words changed."""
    changed = 0
    for shared, group in collisions(words).items():
        try:
            proposals = resolve(shared, group)
        except Exception as error:  # noqa: BLE001 — a failed group falls back to numbering below
            print(f"  could not disambiguate {shared!r}: {error}")
            proposals = {}
        prompts = [proposals.get(word["ref"]) for word in group]
        if all(_usable(p) for p in prompts) and len(set(prompts)) == len(prompts):
            for word, prompt in zip(group, prompts, strict=True):
                if word["ru"] != prompt:
                    word["ru"] = prompt
                    changed += 1
            continue
        # Fallback: keep the first word as is and number the others, so no word is lost.
        for index, word in enumerate(group[1:], start=2):
            word["ru"] = f"{shared} ({index})"
            changed += 1
    return changed
