# Language Assistant Bot

Telegram bot for vocabulary learning with translation and spaced repetition.

Each deployment is fixed to one language pair (default: Polish <-> Russian). It auto-detects which of the two
languages you typed (by script — Cyrillic vs Latin) and translates to the other, lets you save the word, and
schedules reviews with FSRS or the original SM-2 style algorithm (`SCHEDULER`, per deployment).

## Features

- Auto-detect which of the deployment's two languages you typed (by script) and translate to the other
- Translate text with DeepL (`DEEPL_API_KEY` required)
- Show multiple translation options and save the chosen one
- Import your own word list from a CSV file (a Quizlet export works): send it to the bot, or use
  "Import a word list" on the app's Add tab
- Background due-card polling with one consolidated "N cards to review" reminder per user, sent at fixed
  local times the user picks with `/reminders` (1, 2 or 3 times a day); reviews happen in the Mini App
- Self-grading flow (`Again`, `Hard`, `Good`, `Easy`, each showing when the card would come back) in the
  Telegram Mini App
- Review direction follows how well you know a card: recognise it first, produce it later
- The same app installs on a phone's home screen and works without Telegram (sign in with a `/login` code
  from the bot): reviews, translate and save, the wordbank, settings and push reminders, one app for every
  language pair (see [Mini App](#mini-app-telegram-web-app))
- PostgreSQL persistence via SQLAlchemy ORM

## Tech stack

- Python 3.14+
- [`python-telegram-bot`](https://github.com/python-telegram-bot/python-telegram-bot)
- [`httpx`](https://www.python-httpx.org/)
- [`SQLAlchemy`](https://www.sqlalchemy.org/)
- [`uv`](https://docs.astral.sh/uv/) for dependency and task execution

## Quick start

1. Install dependencies:

```bash
uv sync --extra dev
```

2. Create a `.env` file in the repo root:

```env
BOT_TOKEN=your_telegram_bot_token
TRANSLATOR=deepl
SOURCE_LANG=PL
TARGET_LANG=RU
NATIVE_LANG=RU
DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant
DUE_POLL_INTERVAL=45
SHORT_REVIEW_INTERVAL_MINUTES=10
ADMIN_USER_IDS=123456789
```

3. Run the bot:

```bash
uv run vocab-bot
```

## Configuration

Environment variables:

- `BOT_TOKEN` (required): Telegram bot token.
- `TRANSLATOR` (optional): currently only `deepl` is supported. Default: `deepl`.
- `DEEPL_API_KEY` (required): DeepL API key.
- `DEEPL_PLAN` (optional): `auto`, `free`, or `pro`. Default: `free`.
- `SOURCE_LANG` / `TARGET_LANG` (optional): this deployment's fixed language pair. Defaults: `PL` / `RU`.
  Direction is auto-detected per message by script (Cyrillic vs Latin), so one of the two must be a
  Cyrillic-script language (e.g. `RU`) and the other Latin-script (e.g. `PL`) — the order between them
  doesn't matter. To support a different pair, run a separate deployment (new bot token, `.env`, database)
  rather than reconfiguring this one.
- `NATIVE_LANG` (recommended): the learner's own language; must be one of `SOURCE_LANG`/`TARGET_LANG`.
  It decides which side of a card each review shows — see [Review direction](#review-direction).
  Unset, every review picks a side at random. There is no default because which of the two languages is
  the learner's differs per deployment.
- `DATABASE_URL` (optional): PostgreSQL SQLAlchemy URL. Default: `postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant`.
- `DUE_POLL_INTERVAL` (optional): polling interval in seconds (minimum 15). Default: `45`.
- `SHORT_REVIEW_INTERVAL_MINUTES` (optional): short review delay in minutes used for first review and resets after `Again` (minimum 1). Default: `10`.
- `ADMIN_USER_IDS` (optional): comma-separated Telegram user IDs allowed to manage user access.
- `WORDBANK_PATH` (optional): path to a parsed topic-dictionary JSON file (see "Wordbank" below). Unset by
  default — the `/wordbank` command only exists on deployments where this is set.
- `EXERCISES_PATH` (optional): folder of grammar-test JSON files (fill-in-the-gap exercises, the app's Tests
  tab; see "Grammar tests" below). Read by the API process only. Unset by default — no Tests tab.
- `WEBAPP_URL` (**required**): public `https://` URL of the Telegram Mini App (see "Mini App" below). The bot
  sets it as the Menu Button and puts an "Open in app" button on review reminders; reviews happen only there,
  so the bot refuses to start without it.
- `WEBAPP_API_HOST` / `WEBAPP_API_PORT` (optional): bind address/port of the Mini App API process
  (`python -m vocab_bot.webapi`). Defaults: `127.0.0.1` / `8080`.
- `WEBAPP_INITDATA_MAX_AGE` (optional): max accepted age of Telegram `initData` in seconds (minimum 60).
  Default: `86400`.
- `VAPID_PRIVATE_KEY` (optional): turns on push reminders to the installed app (Web Push); make one with
  `uv run python scripts/generate_vapid_key.py`. Pairs that share one installed app must use the same key.
- `APP_NAME` (optional): the installed app's name (e.g. `Vocab`). Default: "Vocab" plus the foreign
  language, e.g. "Vocab DE".
- `TTS_VOICES` (optional): per-language voice overrides for pronunciation, `LANG:voice` comma-separated
  (see `edge-tts --list-voices`); see `TTS_PROVIDER` under [Bot usage](#bot-usage).

## Bot usage

- Send `/start` to see instructions.
- Send `/menu` (or `/settings`) to open an interactive settings menu (interface language, reminder frequency).
- Send `/locale ru` (or `/localization ru`) to switch bot interface language to Russian.
- Send `/timezone Europe/Warsaw` (or `/tz Europe/Warsaw`) to set your local timezone for review times and reminders.
- Send `/reminders 1`, `/reminders 2` or `/reminders 3` to choose how many review reminders a day you get
  (default 1). They go out at 09:00 / 09:00 and 19:00 / 09:00, 14:00 and 19:00 in your timezone, and only
  when you actually have cards to review. `/reminders 08:30` (or `/reminders 1 08:30`) moves the once-a-day
  reminder to your own time; the installed app has the same choice under Settings.
- Send `/login` to get a one-time code for signing in to the installed app (valid for ten minutes).
- Send a word/phrase in either of the deployment's two languages — the bot detects which one and translates
  to the other.
- Click `Save & learn` to create/update a card.
- Send a `.csv` file (as a document) to import a whole word list: one word and its translation per line,
  separated by a comma, semicolon or tab (a Quizlet "question,answer" export works as is). The columns may be
  in either order, even line by line: each cell's language is detected by script, so a header row is skipped
  on its own. Every pair is saved like `Save & learn` (a word you already have gets the translation added to
  its card, its schedule untouched), first review in `SHORT_REVIEW_INTERVAL_MINUTES`. The bot replies with how
  many cards were added, how many words you already had and how many lines it skipped. Up to 512 KB and 1000
  words per file, UTF-8 (or UTF-16); parsing lives in `vocab_bot/word_csv.py`. The app's Add tab has the same
  import.
- When cards are due, the bot sends one "N cards to review" reminder at your next reminder time, with an
  **Open in app** button (also reachable any time via the Menu Button next to the input field). Reviews
  happen only in the Mini App.
- Flip the card, then grade yourself (each button shows when that grade would bring the card back):
  - `Again` -> you did not recall it: back in 10 minutes, progress reset
  - `Hard` -> recalled, with effort: a shorter gap than Good (under SM-2 it counts as Good)
  - `Good` -> recalled: standard interval growth
  - `Easy` -> recalled instantly: a much longer gap; on a new card it skips the 10-minute steps
- A 🔊 button on the card plays the foreign word (`TTS_PROVIDER=edge`: Microsoft's neural voices through
  the unofficial, keyless `edge-tts`; `none` turns it off). Each clip is synthesised once and cached under
  `TTS_CACHE_DIR`, so it keeps working for words already heard if the service ever goes away. Another
  engine (Piper, a cloud TTS) is one class implementing `SpeechSynthesizer` in `vocab_bot/speech.py`.
- `SCHEDULER=fsrs` uses [FSRS](https://github.com/open-spaced-repetition/py-fsrs), which times each review
  for a `DESIRED_RETENTION` chance of recall (default 0.9) and caps gaps at `MAX_INTERVAL_DAYS` (365);
  `sm2` keeps the original algorithm. Switching either way needs no migration. Every grade is logged to
  `review_logs`, the history FSRS's weights (`FSRS_PARAMETERS`) can later be fitted to.

## Wordbank (topic-dictionary batch-add)

On deployments with `WORDBANK_PATH` set, `/wordbank` lets a user browse a pre-parsed topic dictionary
(section → topic) and add every word in a topic as a card in one tap, skipping any word they've already
saved. Each Russian pair has its own, built from the matching commercial print dictionary (T&P Books
"9000 слов" topic dictionaries): RU↔PL, RU↔EN and RU↔DE.

**The parsed dictionary JSON (and its source PDF) are intentionally never committed to this repo** — this
repo is public, and that content is copyrighted. `scripts/parse_ru_pl_dictionary.py` (requires `pdftotext`
from poppler) regenerates the JSON locally from the source PDF; deploy the resulting file directly to the
target host outside of git (e.g. `scp`), the same way `.env` is deployed:

```bash
uv run python scripts/parse_ru_pl_dictionary.py "path/to/source.pdf" data/ru_pl_dictionary.json
scp data/ru_pl_dictionary.json <host>:/home/app/language-assistant/data/ru_pl_dictionary.json
```

The RU↔EN and RU↔DE books print a transliteration in a private font instead of IPA, so they have their own
parser, `scripts/parse_tp_dictionary.py <en|de> <source.pdf> <output.json> [--debug]`. For German it turns
the book's gender marks into articles (`Stadt (f)` → `die Stadt`); `--debug` lists any body line it could
not place, which should be none but the back-cover ISBN.

Then set `WORDBANK_PATH=data/ru_<lang>_dictionary.json` in that deployment's `.env` and restart the bot.
Any Russian pair can use a wordbank: words are `{ru, foreign}` (the RU↔PL file's older `pl` key still loads).

## Grammar tests (fill-in-the-gap)

On deployments with `EXERCISES_PATH` set, the app gets a Tests tab: exercises like a course book's "fill in
the gap with the right form" (e.g. "Co lubisz pić? ___ (zielona herbata)" → "Zieloną herbatę"), listed by
topic. A sentence can have several gaps; each gap allows 3 tries; the check ignores case and spaces but not
diacritics, and the score is kept per user. The exercises are JSON files made **offline** from screenshots
(`scripts/exercises/import_folders.py` for a folder per topic, `extract.py` for one screenshot, both with
Claude; or by asking Claude Code), reviewed next to their screenshots (`scripts/exercises/review.py`), checked
with `scripts/exercises/validate.py` and deployed like the wordbank (never
committed: they come from course material). Workflow and file format: [`docs/exercises.md`](docs/exercises.md).

## Mini App (Telegram Web App)

The full-screen review UI that opens inside Telegram — the only place cards are reviewed. It consists of a
Svelte frontend (`webapp/`)
and a FastAPI backend (`vocab_bot/webapi/`) that runs as a **separate process** next to the bot and talks to
the same PostgreSQL database:

```bash
uv sync --extra api
uv run vocab-bot-api        # or: python -m vocab_bot.webapi  (binds WEBAPP_API_HOST:WEBAPP_API_PORT)
```

Requests are authenticated with Telegram `initData` (HMAC-signed by Telegram with your bot token), so there
are no passwords; access follows the same allow/block list as the chat. The same frontend also runs as an
installed app outside Telegram: the user sends `/login` to the bot, types the code into the app and gets a
long-lived token (`Authorization: Bearer`), still for the same Telegram account, cards and settings. With
`VAPID_PRIVATE_KEY` set it gets push reminders instead of Telegram messages, and one site can serve a single
app for every language pair. `WEBAPP_URL` (required)
is the public `https://` URL where the frontend is served; the bot uses it for the Menu Button and the "Open
in app" button on review reminders. Design, API contract, implementation plan and VPS deployment guide:
[`docs/miniapp/`](docs/miniapp/README.md).

### Review direction

Which side of a card a review shows is not a coin flip — it follows how well you know the word, so the
easier direction comes first and the harder one only once the word has stuck. `NATIVE_LANG` says which of
the two languages is yours; the other one is the language you are learning.

| Card's `repetition` | Stage | Prompt | You recall |
|---|---|---|---|
| 0–2 | recognition | the foreign word | your own language |
| 3–5 | mixed | random side | the other side |
| 6+ | production | your own language | the foreign word |

`repetition` is the card's streak of successful reviews (it comes from the SM-2 state and resets to 0 on
`Again`), so a word you lapse on drops back to recognition until you rebuild the streak. Without
`NATIVE_LANG`, or on a card where neither side is the native language, the direction stays random at every
stage — that is the pre-`NATIVE_LANG` behaviour. The thresholds live in `vocab_bot/services/reviews.py`
(`RECOGNITION_MAX_REPETITION`, `MIXED_MAX_REPETITION`).

#### One card per word, whichever language you type

Cards are keyed by `(user_id, source_lang, target_lang, source_text)`, and the side a word landed on used
to depend on the language you happened to type — so `dom` and `дом` became two separate cards for the same
word, each with its own review schedule. With `NATIVE_LANG` set, every card is stored native-language-first
(`canonical_sides()` in `vocab_bot/services/orientation.py`), so both typing directions and the wordbank
land on one card.

A word can of course have several translations, so the target side of a card is a short list rather than a
single string (`vocab_bot/translations.py`). Saving a word you already have never overwrites it: the card
keeps the review progress it earned, and the new translation is appended only if the card doesn't already
have it, up to `MAX_TRANSLATIONS` (4).

```
wordbank adds:  тапочки → kapcie (l.mn.)
you save:       тапочки → pantofle        ⇒  тапочки → kapcie (l.mn.); pantofle
you save:       тапочки → kapcie          ⇒  unchanged — same word, and the noted form is kept
```

Matching ignores case and parenthesised grammar notes, so a hand-typed `kapcie` never strips the
wordbank's `(l.mn.)`. The wordbank itself only ever inserts words you don't have; it leaves existing cards
untouched.

Cards saved before this change still sit whichever way round they were typed. Reviews are unaffected
(direction is computed from `NATIVE_LANG`, not from the stored side), but the duplicates linger until you
run the one-off migration:

```bash
uv run python -m scripts.canonicalize_card_orientation           # dry run: prints the plan, writes nothing
uv run python -m scripts.canonicalize_card_orientation --apply   # after a pg_dump, with the services stopped
```

It flips lone cards in place (same row, same progress), and where a mirrored pair exists it merges them:
the better-learned schedule wins, the sooner review date survives, and both translations are kept on the
surviving card.

## User access management

The bot stores each Telegram user it sees in the PostgreSQL database. New users are blocked by default, and admins can switch access on or off with:

- `/users`: show recently seen users and their Telegram IDs.
- `/block_user <telegram_user_id>`: disable a user's access to translations, saves, reviews, and review reminders.
- `/allow_user <telegram_user_id>`: enable access again.

Users can set their timezone with `/timezone <iana_timezone>`, for example `/timezone Europe/Warsaw`.
The bot stores this on the user record and uses it when showing review dates and times and when scheduling
the daily review reminders (`/reminders`, also in `/menu`).

Set `ADMIN_USER_IDS` to your Telegram user ID before using these commands.

## Deploy

**Production runs on a VPS** — bot, Mini App API, Postgres and nginx on one host, two language pairs side by
side. The maintained guide is [`docs/miniapp/deployment.md`](docs/miniapp/deployment.md) (provisioning, base
setup, Postgres, systemd units, nginx + TLS, frontend publish, updating, backups, second language pair).

### Legacy: Raspberry Pi (chat-only era)

The section below predates the Mini App and is kept for the Postgres/systemd/`uv` steps, which are still
accurate. Note that `WEBAPP_URL` is now **required** and the Mini App needs a public `https://` origin, so a
Pi on a home network alone is no longer a complete deployment — pair it with a VPS or a tunnel for the
frontend + API (see the "Alternative" section at the end of `deployment.md`).

This section describes a deployment on Raspberry Pi OS with:

- `systemd` service for auto-start/restart
- local PostgreSQL
- project managed with `uv`

The commands below assume:

- user: `pi`
- app dir: `/home/pi/language-assistant`
- service name: `language-assistant-bot`

Adjust paths/usernames if your setup differs.

### 1) Prepare the Pi

Update OS and install required packages:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl ca-certificates postgresql postgresql-contrib
```

Install `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Reload shell so `uv` is available:

```bash
source "$HOME/.local/bin/env"
```

### 2) Clone project and create a dedicated environment

```bash
cd /home/pi
git clone <your-repo-url> language-assistant
cd language-assistant
uv venv .venv --python 3.14
uv sync --frozen
```

This creates an isolated virtual environment for this project at `/home/pi/language-assistant/.venv`.

### 3) Configure PostgreSQL

Create DB user and DB for the bot:

```bash
sudo -u postgres psql -c "CREATE ROLE langbot WITH LOGIN PASSWORD 'change_me_strong_password';"
sudo -u postgres psql -c "CREATE DATABASE language_assistant OWNER langbot;"
```

Optional: test connectivity:

```bash
psql "postgresql://langbot:change_me_strong_password@localhost:5432/language_assistant" -c "SELECT 1;"
```

### 4) Configure environment

Create `.env` in repo root:

```env
BOT_TOKEN=your_telegram_bot_token
TRANSLATOR=deepl
DEEPL_API_KEY=your_deepl_key
DEEPL_PLAN=free

SOURCE_LANG=PL
TARGET_LANG=RU
NATIVE_LANG=RU

DATABASE_URL=postgresql+psycopg://langbot:change_me_strong_password@localhost:5432/language_assistant
DUE_POLL_INTERVAL=45
SHORT_REVIEW_INTERVAL_MINUTES=10
ADMIN_USER_IDS=123456789
```

Find your Telegram user ID (for `ADMIN_USER_IDS`) via bots like `@userinfobot`.

### 5) First run (manual check)

Before creating a service, verify the bot starts from the dedicated environment:

```bash
cd /home/pi/language-assistant
source .venv/bin/activate
python -m vocab_bot
```

Stop it with `Ctrl+C` after confirming no startup errors.

### 6) Create systemd service

Create service file:

```bash
sudo tee /etc/systemd/system/language-assistant-bot.service >/dev/null <<'EOF'
[Unit]
Description=Language Assistant Telegram Bot
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/language-assistant
EnvironmentFile=/home/pi/language-assistant/.env
ExecStart=/home/pi/language-assistant/.venv/bin/python -m vocab_bot
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now language-assistant-bot
```

### 7) Operate and monitor

Check status:

```bash
sudo systemctl status language-assistant-bot
```

Follow logs:

```bash
journalctl -u language-assistant-bot -f
```

Restart service:

```bash
sudo systemctl restart language-assistant-bot
```

### 8) Update deployment

When you push new code:

```bash
cd /home/pi/language-assistant
git pull origin main
uv sync --frozen
sudo systemctl restart language-assistant-bot
```

### 9) Common issues

- **`FATAL: role ... does not exist`**
  - `DATABASE_URL` points to a PostgreSQL user that is not created.
- **`password authentication failed`**
  - user/password in `DATABASE_URL` does not match Postgres role credentials.
- **Bot starts but does nothing**
  - check `BOT_TOKEN`, then inspect logs with `journalctl -u language-assistant-bot -f`.
- **`DEEPL_API_KEY is required`**
  - add `DEEPL_API_KEY` in `.env` and restart service.
- **`psycopg-binary ... doesn't have a source distribution or wheel for ... armv7l`**
  - use `psycopg` (not `psycopg[binary]`) in project dependencies, then run `uv lock` and redeploy.

### 10) Supporting another language pair

Each deployment handles exactly one fixed pair (`SOURCE_LANG`/`TARGET_LANG`). To support a different pair,
don't reconfigure this deployment — run a second one next to it: new Telegram bot from `@BotFather` (new
`BOT_TOKEN`), its own checkout, `.env`, database, service pair, API port and hostname. The exact convention
is in `docs/miniapp/deployment.md`, "Second language pair on the same host".

## Development

Backend: `uv sync --extra dev --extra api`, then `uv run --extra dev pytest`. Frontend (`webapp/`, Node ≥ 20):
`npm ci`, `npm test`, `npm run check`, `npm run build`. Pre-commit runs ruff, shellcheck and pytest on every
commit, and [CI](.github/workflows/ci.yml) runs the same checks plus the frontend build on every push and
pull request.

### Continuous integration

`.github/workflows/ci.yml` has two jobs, both of which must pass:

| Job | Runs |
|---|---|
| `ruff + pytest` | `uv sync --frozen --extra dev --extra api`, `ruff check`, `ruff format --check`, `pytest`, `shellcheck scripts/*.sh` |
| `svelte-check + vitest` | `npm ci`, `npm run check`, `npm run test`, `npm run build` |

`--frozen` means a dependency change that was not committed to `uv.lock` fails the build rather than
silently resolving to something else. The frontend build runs in CI because the VPS has no Node: the
`dist/` that gets deployed is built on a laptop, so this is the only automated check that it still builds.

### Run Ruff

Check lint issues:

```bash
uv run --extra dev ruff check .
```

Auto-fix safe lint issues:

```bash
uv run --extra dev ruff check . --fix
```

Format code:

```bash
uv run --extra dev ruff format .
```

### Pre-commit setup

Install hooks once per clone:

```bash
uv run --extra dev pre-commit install
```

After this, hooks run automatically on every `git commit`.

### Pre-commit commands

Run all hooks on all files:

```bash
uv run --extra dev pre-commit run --all-files
```

Run hooks only on currently staged files:

```bash
uv run --extra dev pre-commit run
```

Update hook versions in `.pre-commit-config.yaml`:

```bash
uv run --extra dev pre-commit autoupdate
```

If hooks modified files (for example `ruff --fix` or `ruff format`), re-stage and commit again:

```bash
git add -A
git commit
```

## Project layout

- `vocab_bot/__main__.py`: app bootstrap and scheduler setup
- `vocab_bot/config.py`: environment-driven settings
- `vocab_bot/handlers/`: Telegram command/message/callback handlers
- `vocab_bot/services/`: bot business logic services
- `vocab_bot/repositories/`: repository layer over DB methods
- `vocab_bot/persistence/`: ORM models, datatypes, and DB store mixins
- `vocab_bot/translate.py`: translation provider (DeepL)
- `vocab_bot/lang_detect.py`: script-based (Cyrillic vs Latin) direction auto-detection
- `vocab_bot/wordbank.py`: topic-dictionary data model and loader (see "Wordbank" above)
- `vocab_bot/exercises.py`: grammar-test file format, loader and answer check (see "Grammar tests" above)
- `vocab_bot/srs.py`: SM-2 style scheduling logic
- `vocab_bot/speech.py`: text-to-speech providers behind `SpeechSynthesizer` (edge-tts today)
- `vocab_bot/scheduling.py`: the SM-2 and FSRS schedulers behind one interface (review + button previews)
- `vocab_bot/translations.py`: folding several translations of one word onto a single card
- `vocab_bot/db.py`: database facade and lifecycle
- `vocab_bot/services/notifications.py`: who gets the consolidated "cards to review" reminder and when
- `vocab_bot/webapi/`: FastAPI backend of the Mini App (separate process, `initData` auth)
- `webapp/`: Svelte frontend of the Mini App (built locally, deployed as static files)
- `docs/miniapp/`: Mini App design, API contract, implementation plan and the VPS deployment guide
- `docs/new-bot-playbook.md`: reusable recipe (stack, layer rules, conventions, testing, deployment, bootstrap checklist)
  for starting another Telegram bot from this project
- `scripts/check_deployment.sh`: post-deploy smoke check, run on the host (see
  [`docs/miniapp/deployment.md`](docs/miniapp/deployment.md) § 8)
- `scripts/canonicalize_card_orientation.py`: one-off migration that stores existing cards
  native-language-first and merges mirrored duplicates (see [Review direction](#review-direction))
- `scripts/parse_ru_pl_dictionary.py`: dev-only tool that regenerates the wordbank JSON from the source PDF
