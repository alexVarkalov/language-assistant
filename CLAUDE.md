# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`vocab_bot` — a Telegram bot for vocabulary learning. Each deployment is fixed to one language pair (default:
Polish ↔ Russian via `SOURCE_LANG`/`TARGET_LANG`) and auto-detects, per message, which of the two languages the
user typed (script-based: Cyrillic vs Latin — see `lang_detect.py`) before translating to the other via DeepL.
There is no per-user language-pair selection; a different pair means a separate deployment (new bot token,
`.env`, database). Users save translations as cards and get spaced-repetition reviews with an SM-2-style
algorithm. Async, built on `python-telegram-bot` v22, with PostgreSQL/SQLAlchemy persistence.

This project was originally scaffolded in Cursor; the architecture/convention rationale that came from those
rules is captured below (the original rules file is no longer in the repo).

**Telegram Mini App**: a Svelte frontend (`webapp/`) plus a FastAPI backend (`vocab_bot/webapi/`, run as a
separate process via `vocab-bot-api`) give the bot a full-screen review UI. Design, API contract, phased plan
and VPS deployment live in `docs/miniapp/` — read `docs/miniapp/README.md` first when touching anything
Mini App related. `WEBAPP_URL` is required: reviews and due reminders happen only in the app (the chat
review flow was removed on 2026-09-14); chat still handles translation, saving and the wordbank.

**Installed app (PWA)**: the same frontend can be added to a phone's home screen and used without Telegram,
for the owner and people they allow. It signs in with a one-time code from the bot's `/login` and then sends
`Authorization: Bearer <token>` instead of `tma <initData>` (`services/app_auth.py`, tables `login_codes` /
`app_sessions`; details in `docs/miniapp/api.md`). The account is the same Telegram user, so access control,
cards and settings are shared. Not meant for app stores: the wordbanks are copyrighted. Keep both auth paths
working in every change to `webapi/` and `webapp/`. Roadmap (phase 1 shipped; phase 2 — Add tab with
translate + save, `webapi/routes/translations.py` — done; phase 3 — Wordbank and Settings tabs,
`webapi/routes/wordbank.py` / `settings.py` — done; phase 4 — Web Push, `webapi/routes/push.py` — done;
phase 5 — one app for all pairs: the PL site proxies the other APIs under `/<id>/api` and lists them in
`/pairs.json`, the app keeps a token per pair, `lib/pairs.ts` — done):
`docs/miniapp/README.md` § "Installed app". All pairs that share the app need the same `VAPID_PRIVATE_KEY`.

**Starting another bot?** `docs/new-bot-playbook.md` distills this project's stack, layer rules, conventions,
testing approach, deployment recipe and a bootstrap checklist into a copyable recipe for a new Telegram bot repo.

## Commands

```bash
# Install deps (dev extras include pytest, ruff, pre-commit)
uv sync --extra dev

# Run the bot
uv run vocab-bot            # or: python -m vocab_bot

# Run the Mini App API (separate process; needs `--extra api` installed)
uv sync --extra dev --extra api
uv run vocab-bot-api        # or: python -m vocab_bot.webapi

# Lint / format
uv run --extra dev ruff check .
uv run --extra dev ruff check . --fix
uv run --extra dev ruff format .

# Tests
uv run --extra dev pytest
uv run --extra dev pytest tests/handlers/test_commands.py
uv run --extra dev pytest tests/handlers/test_commands.py::test_cmd_start_access_disabled
uv run --extra dev pytest -k "review"

# Pre-commit (runs ruff-check --fix, ruff-format, shellcheck, pytest on every commit)
uv run --extra dev pre-commit install       # once per clone
uv run --extra dev pre-commit run --all-files

# Post-deploy smoke check, run on the droplet (see docs/miniapp/deployment.md § 8)
bash scripts/check_deployment.sh <service-prefix> <api-port>
```

`.github/workflows/ci.yml` runs the same checks on every push and pull request (`uv sync --frozen`, ruff,
pytest, shellcheck; plus `npm run check`/`test`/`build` for `webapp/`). Pre-commit is per clone and easy to
forget — CI is what actually gates.

Requires Python 3.14+. `DEEPL_API_KEY` is required at startup — `TRANSLATOR` only supports `deepl` (MyMemory is
disabled in `config.py`). `DATABASE_URL` defaults to a local Postgres instance; there is no SQLite fallback.
`.env.example` mirrors these current defaults.

## Architecture

Strict 4-layer stack, dependencies flow one way only:

```
handlers  ─┐
webapi    ─┴─►  services  →  repositories  →  persistence (store mixins + ORM)
                    ↓
            config, i18n, translate.py (external APIs)
```

- **`handlers/`** — Telegram `Update`/`ContextTypes` entry points. Thin: guard on missing
  `effective_user`/`effective_message`, call `record_user_seen()`, check `user_has_access()`, delegate everything
  else to services. No SQL, no business logic here. All handlers register in `handlers/__init__.py` via
  `register_handlers(application)` — that's the single source of truth for commands/callbacks wired up.
- **`webapi/`** — the Mini App's HTTP entry point (FastAPI), a *sibling* of `handlers/`, not a layer above
  it. `auth.py` validates Telegram `initData` (pure, no FastAPI), `deps.py` turns it into a `BotUser` via
  `UserService.record_seen()` + `user_has_access()` — or, for `Authorization: Bearer <token>` from the
  installed app, via `AppAuthService.user_for_token()` + `UserService.get_user()` + the same access check;
  `CurrentUser` hides which one it was, so new routes need nothing extra. Routes call one service method and return a pydantic
  schema. Never imports `handlers/` (that tree imports `telegram`). `create_app(settings, db=...)` builds its
  own `Database` in the lifespan; tests inject `AsyncMock` services on `app.state` and drive it with
  `httpx.ASGITransport`.
- **`services/`** — business logic/orchestration (`UserService`, `TranslationService`, `ReviewService`,
  `DueNotificationService`, `WordbankService`, `SpeechService`, `AppAuthService`, `PushService`,
  `ExerciseService`). Take
  repositories + `Settings` via constructor injection. Never import `telegram`.
- **`repositories/`** — thin async facades over `Database` store methods, one per aggregate (users, cards,
  pending). Domain-oriented method names, not SQL-oriented.
- **`persistence/`** — `models.py` (SQLAlchemy ORM, `*Record` suffix), `types.py` (frozen dataclasses returned
  upward, e.g. `BotUser`, `Card`), store mixins (`UserStore`, `CardStore`, `PendingStore`, `AppAuthStore`, `PushStore`, `ExerciseStore`) each exposing a sync
  `_x_sync` method wrapped by an async `def x` via `asyncio.to_thread`, and `utils.py` for ORM→domain mappers
  (`to_user()`, `to_card()`, `utc_now()`). `db.py`'s `Database` class inherits all store mixins; `init()` runs
  `create_all` plus additive raw-SQL migrations (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`) — no Alembic yet.

The API process loads the wordbank itself (same `WORDBANK_PATH`; `app.state.wordbank_service` is None without it).
Grammar tests (`EXERCISES_PATH`, `vocab_bot/exercises.py`, `services/exercises.py`) are API-only: the bot never
loads them, so `bot_data` has no exercise service. The exercises are JSON files made offline from textbook
screenshots (`scripts/exercises/`, `docs/exercises.md`) — no screenshot or LLM code runs in the bot or the API;
only runs and answers are in the database. Like the wordbank JSON they are course-derived: `data/` only, never committed.

Dependencies are wired in `__main__.py::_post_init` and stashed on `application.bot_data` (`settings`, `db`,
`http_client`, `user_service`, `translation_service`, `review_service`, `due_notification_service`,
`app_auth_service` (for `/login`), `wordbank_service` when `WORDBANK_PATH` is set and `push_service` when
`VAPID_PRIVATE_KEY` is; the set is pinned by
`tests/test_main_post_init.py`) — no global singletons. The due-card reminder job (`due_poll`,
in `handlers/reviews.py`) is registered there via `job_queue.run_repeating`: it
sends one consolidated "N cards to review → Open app" message per user, and `DueNotificationService`
(`services/notifications.py`) owns the who/when: each user picks 1, 2 or 3 reminders a day
(`users.reminders_per_day`, via `/reminders` or the `/menu` picker), which map to local-time slots
(09:00 / 09:00+19:00 / 09:00+14:00+19:00 in the user's timezone, UTC fallback; the once-a-day slot moves to
`users.daily_reminder_time` when the user picks one: `/reminders 08:30`, `PUT /api/settings`,
`reminder_times()` in `services/notifications.py`); a reminder goes out on the
first poll after a slot if the user has due cards and `users.due_notified_at` is older than that slot.
With `push_service` set, `due_poll` first tries the user's Web Push subscriptions (installed app,
`services/push.py` + `vocab_bot/webpush.py`) and sends the Telegram message only when no device accepted it.

### Conventions worth knowing before editing

- **Docs are part of the change**: every commit that changes behaviour, a setting, a command, an endpoint or
  the deployment updates the matching docs in the same commit, without being asked. Before committing, go
  through this map for the files the diff touches and grep the docs for the names you changed (old ones
  too, to catch stale text):

  | Code | Docs |
  |---|---|
  | `config.py` (a setting) | `.env.example`, README § Configuration, `.env` sample in `docs/miniapp/deployment.md` § 3 if a deployment needs it |
  | `handlers/` (a command, chat behaviour) | README § Bot usage / § Wordbank; the bots' `/` menus by hand (see below) |
  | `webapi/routes/`, `webapi/schemas.py` | `docs/miniapp/api.md` |
  | `webapp/` (a screen, app behaviour) | `docs/miniapp/README.md` § "Installed app" (and its phase table) |
  | host, nginx, systemd, deploy steps | `docs/miniapp/deployment.md`; host-specific values go to memory, never the repo |
  | layering, conventions, a new service | this file |

  Say in the final report which docs were updated, or that none were affected. `tests/test_docs.py`
  catches the mechanical gaps (a setting, command or endpoint nobody documented); whether the text is
  still true is on you.

- **i18n**: all user-facing strings go through `t(locale, key, **kwargs)` in `i18n.py`. When adding a string, add
  the key for every supported locale in the same change — never hardcode English/Russian in handlers.
- **Access control**: new users default to blocked (`is_allowed=False`); `ADMIN_USER_IDS` always bypass. Use
  `user_has_access()` / `require_admin()`, don't reimplement checks.
- **Callback data**: namespaced prefixes (`save:`, `dismiss:`, `menu:`), routed through one
  `CallbackQueryHandler` regex in `handlers/__init__.py`; parse with `data.split(":", maxsplit=N)` and validate
  before `int()`. The `wb:` prefix (wordbank) is the one exception — routed through its own conditionally
  registered `CallbackQueryHandler` in `handlers/wordbank.py`, since the feature itself is conditional.
- **Wordbank data**: `data/ru_{pl,en,de}_dictionary.json` (one per deployment, loaded via `WORDBANK_PATH`)
  are derived from copyrighted commercial dictionaries. This repo is public — **never `git add` that JSON or the source PDF**; both are
  gitignored (`data/`, `*.pdf`). Regenerate with `scripts/parse_ru_pl_dictionary.py` (PL) or
  `scripts/parse_tp_dictionary.py` (EN/DE) and deploy the file
  directly to the target host (like `.env`), not via git.
- **Several wordbanks, books and details**: `WORDBANK_PATH` takes a comma-separated list; a file is either the
  old list of sections or `{"books": [...]}` (`vocab_bot/wordbank.py`). With more than one book `/wordbank`
  asks for the book first. A word may carry `details` (grammar, example + translation, regional note) and a
  `ref`; they land in the nullable `cards.details` (JSONB) / `cards.source_ref` columns, shown on the back of
  the card in the app. Adding a topic **enriches** a card the user already has for the same foreign word
  (`same_word_key`: ignores article, "sich", case, notes) instead of adding a duplicate — only the two details
  columns change, never texts or schedule. Down-migration: `scripts/migrations/2026-12-01_card_details_down.sql`.
- **Goethe A1/A2/B1 wordbank (RU↔DE)**: built offline from the official PDFs by `scripts/goethe/`
  (`build.py`: coordinate-based PDF parsing + Wiktionary check + DeepL examples + LLM-picked Russian per sense,
  all cached in `data/`; `export_wordbank.py` → `data/ru_de_goethe.json`). Needs `--extra wordbank`
  (pdfplumber). PDFs, caches and outputs are copyrighted derivatives: `data/` only, never committed.
- **Bot errors go through `handlers/errors.py::on_error`** (registered last in `register_handlers`): it logs
  the traceback at ERROR and replies `error_generic` in the user's Telegram language, so a failing handler
  never leaves the user without an answer. Network hiccups while polling (no update) are logged as WARNING —
  `check_deployment.sh` and the daily monitor count ERROR lines, and those used to be false alarms. A handler
  may still catch and answer its own expected errors; `on_error` is the safety net.
- **`rowcount` lies for ORM-enabled inserts**: under psycopg, `session.execute(pg_insert(SomeRecord)...)` reports
  `rowcount == -1` even when a row was inserted. To learn whether `ON CONFLICT DO NOTHING` inserted, add
  `.returning(...)` and test `.first() is not None` (see `persistence/app_auth.py`). `FakeSession` cannot catch
  this (it fakes `rowcount` and `first()`; set `execute_first` for `RETURNING` rows), so exercise new SQL
  against a real database on the droplet before calling it done.
- **HTML replies**: `reply_html`/`edit_message_text(parse_mode=HTML)`; escape dynamic content with `html.escape()`.
- **Timestamps**: always UTC-aware (`datetime.now(tz=UTC)`); user timezone stored as IANA string, converted for
  display with `zoneinfo.ZoneInfo`.
- **Never call `job_queue.scheduler.configure()`**: APScheduler's `configure()` replaces the entire
  configuration, so it drops the executor PTB registered for the `JobQueue`. Jobs keep running (APScheduler
  makes itself a default executor) but `JobQueue.stop()` then raises `AttributeError: 'AsyncIOExecutor'
  object has no attribute '_pending_futures'` and the bot exits 1 on every shutdown. The scheduler is
  already UTC. If a scheduler setting is ever genuinely needed, merge `**job_queue.scheduler_configuration`
  into the call. Guarded by `tests/test_main_post_init.py`.
- **New feature = touch layers in order**: persistence → repository → service → handler and/or webapi route.
  Never import `telegram` in `services/` or `persistence/`; never import `fastapi` outside `webapi/`. Helpers
  both entry points need live in `services/` (e.g. `user_has_access`, `build_due_card`).
- **Mini App is mandatory**: `Settings.from_env()` raises without `WEBAPP_URL`; Menu Button, the reminder's
  "Open in app" button and the `/start` hint are unconditional. The optional features are `WORDBANK_PATH` and `VAPID_PRIVATE_KEY` (Web Push).
- **Review direction is earned, not random**: `direction_for_card()` in `services/reviews.py` picks which
  side of a card the queue prompts with, from `Card.repetition` and `Settings.native_lang` (`NATIVE_LANG`,
  one of the pair) — `repetition` 0–2 prompts with the foreign word, 3–5 is random, 6+ prompts with the
  native word so the user produces the foreign one. A card whose languages don't include `native_lang`
  (or a `Settings` without one — `NATIVE_LANG` has no default) falls back to the old random pick. Note `card.source_lang` is whichever
  language the *user typed*, not `SOURCE_LANG`, so never treat "source" as "foreign".
- **Scheduling goes through `vocab_bot/scheduling.py`**: `Sm2Scheduler` and `FsrsScheduler` share one
  interface (`review` → `CardSchedule`, `preview` → date per grade), picked per deployment by `SCHEDULER`
  via `scheduler_from_settings()`; the bot and the API must build the same one (guarded by
  `tests/test_main_post_init.py`). Grades are `quality` 0/2/3/5 (Again/Hard/Good/Easy). FSRS state lives in
  nullable card columns, filled lazily: a card with no `fsrs_state` is converted from its SM-2 fields on
  its first FSRS review, and an SM-2 review clears them — so switching schedulers needs no migration.
  `repetition` stays a success streak under both, because review direction is staged on it.
- **Pronunciation is provider-agnostic**: `vocab_bot/speech.py` holds the engines behind `SpeechSynthesizer`
  (`voice_for`, `synthesize`, `media_type`; only `EdgeTtsSynthesizer` today) and `build_synthesizer()` picks
  one by `TTS_PROVIDER`. Everything else — what text to say (`speakable_text`), which side (the non-native
  one), the disk cache keyed by voice id + text — is in `services/speech.py` and must stay engine-free.
  A new engine = one class + one branch, never changes to the service or the API.
- **Every grade is logged**: `CardStore._update_card_srs_sync` writes a `review_logs` row (the card as it was
  shown + the grade + the new schedule) in the same transaction as the card update. Nothing reads it yet; it
  is the review history a future FSRS scheduler needs to fit its weights. Any new grading path must keep it.
- **Cards are stored native-language-first**: every save path (`TranslationService.save_pending_as_card`,
  `TranslationService.import_csv` — a CSV word list from the chat or `POST /api/cards/import`, parsed by the
  pure `vocab_bot/word_csv.py` — and `WordbankService.add_topic_words`) runs `canonical_sides()` from `services/orientation.py` before hitting
  the repository, so the unique key `(user_id, source_lang, target_lang, source_text)` collapses a word
  typed in either language onto one card. Anything new that creates cards must do the same. `upsert_card`
  never overwrites an existing row: it inserts, or folds the new translation into the card's target side via
  `merge_translations()` (`vocab_bot/translations.py`, a pure module both layers may import), leaving the
  card's SRS state alone. A card's target side is therefore a `"; "`-separated list, and comparisons there
  ignore case and parenthesised notes so the wordbank's `kapcie (l.mn.)` survives a typed `kapcie`.
  Legacy rows saved the other way round still work (direction is computed from `native_lang`, not from the
  stored side); `scripts/canonicalize_card_orientation.py` rewrites them, dry-run by default.

### Production and operations

- **Where it runs**: one DigitalOcean Droplet (Ubuntu 24.04, 1 GB) hosting **three** deployments side by side —
  RU↔PL (with the wordbank), RU↔EN and RU↔DE (API ports 8080/8081/8082) — each with its own checkout, `.env`, database, `bot`+`api` service pair,
  API port and HTTPS hostname. Layout and naming: `docs/miniapp/deployment.md`, sections 0–10 plus "Second
  language pair on the same host". The Raspberry Pi mentioned in older docs is retired (both bots stopped there).
- **Secrets and host specifics are deliberately not in this public repo** (IP, hostnames, tokens, DB password,
  wordbank JSON). The operator's machine has an SSH alias for the droplet and the deployment details in Claude's
  session memory; ask the owner if you don't have them.
- **Update flow** (per checkout, all three must be updated): `git pull` → `uv sync --frozen --extra api` → restart
  the checkout's two services → `bash scripts/check_deployment.sh <prefix> <port>`. Additive DB migrations run
  on service start. The check is not optional: it is the only step that looks at the *bot* unit, and its
  journal window starts before the unit did, so a crash while the previous process was shutting down (the
  `scheduler.configure()` bug below, unnoticed for 15 days) shows up instead of being hidden by the restart. The frontend is built locally
  (`webapp/`: `npm ci && npm run build`) and rsynced to the site root — the VPS has no Node.
- **Monitoring**: a daily cron (`/home/app/bin/monitor-deployments.sh`, 06:30 UTC) runs
  `scripts/check_deployment.sh` for every deployment and messages `ADMIN_USER_IDS` over the bot when a check
  fails; an `OnFailure=alert@%n.service` drop-in on each unit reports a crash immediately. Both are set up in
  `docs/miniapp/deployment.md` § 11. Neither is in this repo: they hold the host's layout and read the token
  from `.env`.
- **Announcements**: `scripts/announce.py` messages every user of all three bots once (dry run by default;
  `docs/miniapp/deployment.md` § "Announcing changes"). The owner alone decides whether a change is worth
  announcing. After shipping something users would notice (a new feature, a changed flow, a fixed annoyance
  they reported), end the report with a short draft in Russian and English (Russian with the formal "вы",
  Telegram HTML, a few lines, no internals) and ask whether to send it; never suggest it for internal
  changes (refactors, docs, tests, ops). Send only after an explicit yes for that text: dry run first and
  report the counts, then `--send`. Never send on your own initiative or because a draft was approved earlier.
- **Backups**: nightly `pg_dump` of every database via cron on the droplet (`/home/app/backups`, 30-day
  retention) plus weekly Droplet snapshots. Restore path is in `deployment.md` §10.
- **Bot command menus are not set by code**: the `/` menu of each bot is configured by hand (BotFather or
  `setMyCommands`). A new command works without it but is not suggested — add it to all three menus by hand.
  As of 2026-12-01 each menu (default scope, English descriptions) is start, menu, locale, timezone,
  wordbank, login.
- **Frontend deploy**: `webapp/public/` (PWA icons) is copied into `dist/` by Vite; rsync `webapp/dist/` to
  **all three** site roots (`/var/www/vocab`, `/var/www/vocab-ru-en`, `/var/www/vocab-ru-de`).
- **Local dev has no Postgres**: unit tests are mock/fake based (see table below); anything DB-related is
  verified on the droplet after deploy (`journalctl -u <service>`, `/api/health`).

### Testing

Layout mirrors source (`tests/handlers/test_commands.py` ↔ `vocab_bot/handlers/commands.py`). Layer-specific
approach:

| Layer | Approach |
|---|---|
| `config.py` | `monkeypatch.setenv`/`delenv` |
| `persistence/*Store` | `tests/persistence/fakes.py` (`FakeSession`, `FakeSessionFactory`) against `_sync` methods |
| `repositories/` | mock `Database` or fake-backed store |
| `services/` | mock repositories |
| `handlers/` | `AsyncMock` services, `SimpleNamespace` fake `Update`/`Context` |
| `webapi/` | `tests/webapi/conftest.py`: `make_init_data()` builds signed `initData`; `app` fixture = `create_app()` with `AsyncMock` services on `app.state` (incl. `app_auth_service`; for Bearer requests set `user_for_token` + `user_service.get_user`, see `test_routes_auth.py`); requests via `httpx.AsyncClient(transport=ASGITransport(app))` |
| `srs.py`, `lang_detect.py`, `wordbank.py` and other pure logic | plain unit tests, no mocks |

Async tests use `@pytest.mark.asyncio`. Shared fixtures/factories live in `tests/helpers.py` (`make_user()`).
