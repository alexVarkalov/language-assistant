"""
One-off bulk import: a folder of exercise screenshots, one subfolder per topic -> exercise JSON files.

    Biernik/Screenshot 2026-06-29 at 14.32.33.png        -> data/exercises/biernik-2026-06-29-at-14.32.33.json
    Celownik/Screenshot 2026-06-29 at 14.57.36.png          (topic "Celownik")

The subfolder's name becomes the topic; each screenshot becomes one exercise (its file name the id, so the
app lists a topic's exercises in screenshot order). All screenshots go to Claude in one Message Batches job
(half the price of single calls; usually done within minutes, at most 24 hours).

Idempotent: a screenshot whose JSON file exists is skipped, so a second run adds only new screenshots (or
retries ones that failed). A submitted batch is remembered in <out>/.import-batch.json: running the script
again while it is in progress waits for it (or, with --no-wait, just reports) instead of paying twice.

    uv sync --extra dev --extra api --extra exercises   # name every extra you use: uv sync removes the rest
    uv run python -m scripts.exercises.import_folders path/to/screenshots --dry-run
    uv run python -m scripts.exercises.import_folders path/to/screenshots

Then review the files ("?" in the summary = answers Claude worked out), run
`python -m scripts.exercises.validate data/exercises` and deploy (docs/exercises.md).
Credentials: `ant auth login`, or ANTHROPIC_API_KEY in the environment or the repo's .env.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from scripts.exercises.common import (
    DEFAULT_MODEL,
    MEDIA_TYPES,
    ExtractionFailed,
    extracted_json,
    request_params,
    summary,
    to_exercise_json,
)
from vocab_bot.config import load_dotenv_if_present
from vocab_bot.exercises import ExerciseFormatError, parse_exercise, slugify

STATE_FILE = ".import-batch.json"
POLL_SECONDS = 30


@dataclass(frozen=True)
class Planned:
    image: Path
    topic: str
    out: Path

    @property
    def exercise_id(self) -> str:
        return self.out.stem


def exercise_id(topic: str, image: Path) -> str:
    stem = re.sub(r"^screenshot[-_ ]*", "", slugify(image.stem))
    return f"{slugify(topic)}-{stem}"[:100].rstrip("-.")


def plan(root: Path, out_dir: Path) -> tuple[list[Planned], list[Planned]]:
    """(to extract, already there): every screenshot in the topic folders under `root`."""
    todo, done = [], []
    seen: dict[str, Path] = {}
    for folder in sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")):
        for image in sorted(p for p in folder.iterdir() if p.suffix.lower() in MEDIA_TYPES):
            item = Planned(image=image, topic=folder.name, out=out_dir / f"{exercise_id(folder.name, image)}.json")
            if item.exercise_id in seen:
                raise SystemExit(f"{image} and {seen[item.exercise_id]} would get the same id {item.exercise_id}")
            seen[item.exercise_id] = image
            (done if item.out.exists() else todo).append(item)
    return todo, done


def write_exercise(item: Planned, extracted: dict) -> str:
    """Writes the file (even one the validator refuses, to fix by hand) and returns a warning or ""."""
    exercise = to_exercise_json(extracted, topic=item.topic)
    warning = ""
    try:
        parse_exercise(item.exercise_id, exercise, source=item.out.name)
    except ExerciseFormatError as error:
        warning = str(error)
    item.out.parent.mkdir(parents=True, exist_ok=True)
    item.out.write_text(json.dumps(exercise, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return warning


def submit(client, todo: list[Planned], model: str, state_path: Path) -> str:  # type: ignore[no-untyped-def]
    requests = {f"img-{index:04d}": item for index, item in enumerate(todo)}
    batch = client.messages.batches.create(
        requests=[
            {"custom_id": custom_id, "params": request_params([item.image], model)}
            for custom_id, item in requests.items()
        ]
    )
    state = {
        "batch_id": batch.id,
        "model": model,
        "requests": {
            custom_id: {"image": str(item.image), "topic": item.topic, "out": str(item.out)}
            for custom_id, item in requests.items()
        },
    }
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"submitted batch {batch.id} with {len(requests)} screenshots")
    return batch.id


def collect(client, state_path: Path, *, wait: bool) -> bool:  # type: ignore[no-untyped-def]
    """Writes the results of the remembered batch once it has ended; False while it is still running."""
    state = json.loads(state_path.read_text(encoding="utf-8"))
    batch_id = state["batch_id"]
    while True:
        batch = client.messages.batches.retrieve(batch_id)
        if batch.processing_status == "ended":
            break
        counts = batch.request_counts
        print(f"batch {batch_id}: {batch.processing_status}, {counts.succeeded} done, {counts.processing} to go")
        if not wait:
            return False
        time.sleep(POLL_SECONDS)

    requests = {
        custom_id: Planned(image=Path(entry["image"]), topic=entry["topic"], out=Path(entry["out"]))
        for custom_id, entry in state["requests"].items()
    }
    written, failed, warnings = 0, [], []
    for entry in client.messages.batches.results(batch_id):  # any order: matched by custom_id
        item = requests.get(entry.custom_id)
        if item is None:
            continue
        if entry.result.type != "succeeded":
            failed.append(f"{item.image}: {entry.result.type}")
            continue
        try:
            extracted = extracted_json(entry.result.message)
        except (ExtractionFailed, ValueError) as error:
            failed.append(f"{item.image}: {error}")
            continue
        if warning := write_exercise(item, extracted):
            warnings.append(warning)
        written += 1
        print(f"\n{item.out.name}  [{item.topic}] {extracted['title']}\n{summary(extracted)}")
    state_path.unlink()
    print(f"\nwrote {written} exercise files; '?' = answers worked out by Claude, check them")
    for line in warnings:
        print(f"fix by hand: {line}", file=sys.stderr)
    for line in failed:
        print(f"failed (run again to retry): {line}", file=sys.stderr)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path, help="folder with one subfolder of screenshots per topic")
    parser.add_argument("--out", type=Path, default=Path("data/exercises"), help="where the JSON files go")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--limit", type=int, help="submit only the first N new screenshots (a trial run)")
    parser.add_argument("--dry-run", action="store_true", help="list what would be extracted; no API call")
    parser.add_argument("--no-wait", action="store_true", help="submit or check, then exit; run again later")
    args = parser.parse_args(argv)

    state_path = args.out / STATE_FILE
    if not args.dry_run:
        load_dotenv_if_present()
        import anthropic  # noqa: PLC0415 — only these offline scripts need the SDK (`--extra exercises`)

        client = anthropic.Anthropic()
        if state_path.exists():
            # The earlier batch's results first; failures are retried by the next run, not this one.
            collect(client, state_path, wait=not args.no_wait)
            return 0

    if not args.root.is_dir():
        print(f"not a folder: {args.root}", file=sys.stderr)
        return 1
    todo, done = plan(args.root, args.out)
    if args.limit is not None:
        todo = todo[: args.limit]
    topics = sorted({item.topic for item in todo + done})
    print(f"{len(topics)} topics; {len(done)} screenshots already imported, {len(todo)} to extract")
    if args.dry_run:
        for item in todo:
            print(f"  {item.topic} / {item.image.name}  ->  {item.out}")
        return 0
    if not todo:
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    submit(client, todo, args.model, state_path)
    collect(client, state_path, wait=not args.no_wait)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
