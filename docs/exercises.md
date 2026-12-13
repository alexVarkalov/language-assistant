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

0. **Take readable screenshots**: zoom the page to 150–200% and capture just the exercise. Below roughly
   350 px wide the letters are a few pixels tall and extraction misreads diacritics or invents answers; the
   review page flags such screenshots. Answers come from what the screenshot shows, so a screenshot of your own
   finished attempt carries your mistakes into the test: prefer the book's key, or check those answers.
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
2. **Review** each exercise next to its screenshot: fix answers, add `alternatives` where more than one answer is
   right, and rework or delete the kinds that don't fit (see "Exercises that don't fit" below):

   ```bash
   uv run python -m scripts.exercises.review data/exercises --screenshots path/to/screenshots
   open data/exercises-review.html
   ```

   The page shows each screenshot beside the sentences with the answers filled in, flags small screenshots and
   files the validator refuses, and keeps your ticks and notes in the browser ("Copy my notes" collects them,
   e.g. to paste to Claude Code). It embeds the course material, so it stays in `data/` (gitignored). If the
   browser won't open the large file from disk, serve it:
   `python3 -m http.server -d data 8765 --bind 127.0.0.1`, then open `localhost:8765/exercises-review.html`.
3. **Validate** (the API refuses to start on a bad file):

   ```bash
   uv run python -m scripts.exercises.validate data/exercises --show
   ```

4. **Deploy** the folder like the wordbank (it is gitignored under `data/`): set `EXERCISES_PATH=data/exercises`
   in that deployment's `.env` once, then copy the folder and restart the **api** service (the bot does not read
   it; exercises are loaded at start, so every change needs the restart). `--delete` removes exercises you
   deleted locally; the import's hidden state file stays behind:

   ```bash
   uv run python -m scripts.exercises.validate data/exercises
   rsync -av --delete --exclude '.*' data/exercises/ <host>:/home/app/language-assistant/data/exercises/
   ssh <host> sudo systemctl restart language-assistant-api
   ```

## Maintaining exercises

Every change is: edit the files in `data/exercises/`, validate, then deploy (step 4: rsync + restart).

- **Fix an answer or a sentence**: edit the JSON. Results are kept (they refer to the id). Answers are checked
  against the file loaded at the api's start, by gap number, so adding or removing gaps while someone is in the
  middle of that test checks their next answers against shifted gaps; they can just start it again.
- **Add exercises**: drop new screenshots into their topic folder and run the import again; only screenshots
  without a JSON file are sent to Claude.
- **Remove an exercise**: move its JSON file away *and* move its screenshot out of the import folder (e.g. to
  `<folder>-skipped/<topic>/`). With only the JSON gone, the next import extracts it again. Its results stay in
  the database but are no longer shown.
- **Rename a topic**: change `topic` in its files (the app groups by that field, not by the file name). Renaming
  a file changes the id and starts its results over.
- **The files are the only copy**: they are not in git, so keep `data/exercises/` in your own backup. The
  server's copy (`/home/app/language-assistant/data/exercises/`) is the fallback.

### Exercises that don't fit

The app accepts exactly the listed answers per gap. Some book exercises need reworking first:

| Kind | Problem | What to do |
|---|---|---|
| Free answer ("Dokończ zdania", "Napisz o sobie") | your own sentences, nothing to check against | delete |
| Matching from a word box ("Dopasuj…") | any noun of the box fits any slot of its verb, but one is accepted | put each slot's base form in the sentence: `Słucham ___ (rock).` |
| Sorting into groups ("Pogrupuj według końcówek") | a group's words can be typed in any order | one word per sentence: `Myślę o ___ (mapa).` |
| Choosing from a box or a list | only the picked word is accepted | keep (strict) or add the other right picks as `alternatives` |
| Whole-sentence answers | another word order is marked wrong | add the usual orders as `alternatives`, or accept the strictness |
| A sentence with more than 10 gaps | the validator refuses it | split it into several sentences |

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
