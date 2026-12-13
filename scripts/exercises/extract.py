"""
Screenshots of one grammar exercise -> an exercise JSON file for EXERCISES_PATH (format: vocab_bot/exercises.py).

For new exercises, one at a time; a whole folder of screenshots goes through `import_folders.py`. Runs on the
owner's machine, never on the server. Claude reads the screenshot(s): each sentence with its gaps and the
answers, copied when the screenshot shows the filled-in exercise, otherwise worked out (those are marked
"?" in the summary: check them). Review the file, then `python -m scripts.exercises.validate`, and deploy it
like the wordbank (docs/exercises.md).

    uv sync --extra dev --extra api --extra exercises   # name every extra you use: uv sync removes the rest
    uv run python -m scripts.exercises.extract shot.png --topic Biernik --out data/exercises/biernik-1.2.json

Credentials: `ant auth login`, or ANTHROPIC_API_KEY (environment or the repo's .env; never the server's).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.exercises.common import (
    DEFAULT_MODEL,
    ExtractionFailed,
    extracted_json,
    request_params,
    summary,
    to_exercise_json,
)
from vocab_bot.config import load_dotenv_if_present
from vocab_bot.exercises import ExerciseFormatError, parse_exercise


def ask_claude(images: list[Path], model: str) -> dict:
    import anthropic  # noqa: PLC0415 — only these offline scripts need the SDK (`--extra exercises`)

    client = anthropic.Anthropic()
    # Server-side fallbacks: if a safety classifier declines (unlikely for textbook pages), the same request
    # is retried on a fallback model instead of failing.
    message = client.beta.messages.create(
        **request_params(images, model), betas=["server-side-fallback-2026-07-01"], fallbacks="default"
    )
    return extracted_json(message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="+", type=Path, help="screenshots of one exercise, in order")
    parser.add_argument("--topic", required=True, help="the topic the app lists it under, e.g. 'Biernik'")
    parser.add_argument("--out", required=True, type=Path, help="data/exercises/<id>.json (the name is the id)")
    parser.add_argument("--title", help="instead of the heading Claude reads off the screenshot")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    args = parser.parse_args(argv)

    if args.out.exists() and not args.force:
        print(f"{args.out} exists; pass --force to overwrite it", file=sys.stderr)
        return 1
    load_dotenv_if_present()
    try:
        extracted = ask_claude(args.images, args.model)
    except (ExtractionFailed, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    exercise = to_exercise_json(extracted, topic=args.topic, title=args.title)
    try:
        parse_exercise(args.out.stem, exercise, source=args.out.name)
    except ExerciseFormatError as error:
        # Still written, so the owner can fix it by hand rather than paying for another call.
        print(f"warning: {error}", file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(exercise, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(summary(extracted))
    print(f"\nwrote {args.out} ({len(exercise['items'])} sentences); '?' = answers worked out by Claude, check them")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
