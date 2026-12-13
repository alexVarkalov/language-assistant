# Grammar tests: from screenshots to the app

Fill-in-the-gap exercises (the course book's "Proszę uzupełnić"), taken in the app's **Tests** tab. A sentence
has one or more gaps, usually with a base form in brackets; the user types the inflected form.

```
Co lubisz pić? [ Zieloną herbatę ] (zielona herbata)
[ Komu ] pomaga Kasia? [ Pani Annie ] (pani Anna)
```

The app lists **topics** first (Biernik, Celownik, …), then a topic's exercises, then the test itself.

## Decisions (2026-12-13)

| Question | Choice |
|---|---|
| Where screenshots are read | **Offline, on the owner's machine** — never in the app or on the server. The app only takes tests; it has no screenshot upload. |
| How exercises reach the bot | **Content files**, like the wordbank: one JSON file per exercise in `EXERCISES_PATH`, rsynced to the host. No upload UI, no exercise tables; edit a test = edit its file. |
| Grouping | Every exercise has a `topic`; a bulk import takes the topic from the screenshot's folder name. |
| Who sees them | Every allowed user of the deployment; results are per user (`exercise_runs`, `exercise_answers`). |
| Checking | Server-side (`vocab_bot/exercises.py`): case, surrounding/repeated spaces and a trailing full stop don't matter; diacritics do (`zielona herbate` is wrong). 3 tries per gap, then the answer is shown and the gap counts as failed. The score is gaps right out of all gaps. |
| Extraction model | `claude-opus-5-5` (`--model` to change it). |

## Workflow

1. **Screenshots → JSON**, one of:
   - **Bulk import** of a folder with one subfolder per topic (the folder name becomes the topic, each
     screenshot one exercise; the id is `<topic>-<screenshot name>`, so a topic's exercises keep screenshot
     order). All screenshots go to Claude in one Message Batches job (half price; usually minutes):

     ```bash
     uv sync --extra dev --extra api --extra exercises   # name every extra you use: uv sync removes the rest
     uv run python -m scripts.exercises.import_folders path/to/screenshots --dry-run
     uv run python -m scripts.exercises.import_folders path/to/screenshots
     ```

     It is idempotent: a screenshot whose JSON file exists is skipped, so running it again adds only new
     screenshots or retries the ones that failed. The submitted batch is remembered in
     `data/exercises/.import-batch.json`, so a second run while it is in progress waits for it (or, with
     `--no-wait`, reports) instead of paying twice.
   - **One screenshot**, `scripts/exercises/extract.py`:

     ```bash
     uv run python -m scripts.exercises.extract shot.png --topic Biernik --out data/exercises/biernik-1.2.json
     ```

   - or give the screenshot to **Claude Code** and ask: *"Turn this exercise into
     `data/exercises/<id>.json` in the format of docs/exercises.md, then run the validator."* No API key needed.

   The scripts need `ant auth login` (or `ANTHROPIC_API_KEY`) on your machine only. They print every sentence
   with its answers; answers Claude worked out because the screenshot showed empty gaps are marked `?` — check
   those.
2. **Review** the files: fix spelling, add `alternatives` where more than one answer is right.
3. **Validate** (the API refuses to start on a bad file):

   ```bash
   uv run python -m scripts.exercises.validate data/exercises --show
   ```

4. **Deploy** the folder like the wordbank (it is gitignored under `data/`), set `EXERCISES_PATH` in that
   deployment's `.env` once, and restart the **api** service (the bot does not read it):

   ```bash
   rsync -av data/exercises/ <host>:/home/app/language-assistant/data/exercises/
   ```

## File format

One file per exercise; **the file name is its id** (lowercase letters, digits, `.`, `_`, `-`). Results refer
to the id, so renaming a file starts its results over. Files starting with `.` are ignored.

```json
{
  "topic": "Celownik",
  "title": "1.2 Proszę dopisać zaimki pytające",
  "instructions": "Wpisz formę w celowniku.",
  "items": [
    { "prompt": "Pożyczyłam pieniądze ___ (twoja siostra).", "answer": "Twojej siostrze" },
    { "prompt": "___ pomaga Kasia? ___ (pani Anna)", "answers": ["Komu", "Pani Annie"] },
    { "prompt": "Kogo kochasz? ___ (mój mąż i moje dziecko).", "answer": "Mojego męża i moje dziecko",
      "alternatives": ["Moje dziecko i mojego męża"] }
  ]
}
```

- `topic`, `title`, `items` (1–100) and each item's `prompt` are required; `instructions` is optional.
- A gap is three or more underscores; a sentence has 1–10. Brackets with the base form stay in the prompt
  where the book has them (the app shows them in italics). An item may instead have a separate `hint`, shown
  after the sentence.
- One gap: `answer` (shown after the third miss) and optional `alternatives` (a list of further accepted
  answers). Several gaps: `answers`, one per gap in reading order, and optional `alternatives`, one list per
  gap (`[[], ["Annie"]]`).
- The app sorts topics by name and a topic's exercises by id (`1.10` after `1.9`).
