"""
Checks grammar-test files before they are deployed (the API refuses to start on a bad one).

    uv run python -m scripts.exercises.validate data/exercises            # every *.json in the folder
    uv run python -m scripts.exercises.validate data/exercises/x.json --show

Prints each exercise's id, title and item count (`--show`: the items, the gap as [answer]); exits 1 if any
file is invalid, naming the file and the problem.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from vocab_bot.exercises import Exercise, ExerciseFormatError, load_exercise_file


def files(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        found.extend(sorted(p for p in path.glob("*.json") if not p.name.startswith(".")) if path.is_dir() else [path])
    return found


def describe(exercise: Exercise, show: bool) -> str:
    lines = [
        f"ok  {exercise.id}: [{exercise.topic}] {exercise.title}, "
        f"{len(exercise.items)} sentences, {len(exercise.gaps)} gaps"
    ]
    if show:
        for number, item in enumerate(exercise.items, start=1):
            text = item.parts[0]
            for gap, part in zip(item.gaps, item.parts[1:], strict=True):
                text += f"[{gap.answer}]{part}"
            hint = f" ({item.hint})" if item.hint else ""
            others = [f"also {', '.join(gap.answers[1:])}" for gap in item.gaps if len(gap.answers) > 1]
            lines.append(f"    {number:>2}. {text}{hint}" + (f"  ({'; '.join(others)})" if others else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path, help="exercise files or folders of them")
    parser.add_argument("--show", action="store_true", help="print every item")
    args = parser.parse_args(argv)

    targets = files(args.paths)
    if not targets:
        print("no exercise files found", file=sys.stderr)
        return 1
    failed = 0
    for path in targets:
        try:
            print(describe(load_exercise_file(path), args.show))
        except (ExerciseFormatError, OSError) as error:
            failed += 1
            print(f"BAD {error}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
