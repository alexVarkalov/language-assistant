# Mini App HTTP API (MVP)

Base path: `/api`. All responses are JSON. All endpoints require authentication unless stated.

## Authentication

```
Authorization: tma <raw window.Telegram.WebApp.initData>
```

See [architecture.md → Authentication](architecture.md#authentication-telegram-initdata) for the validation
algorithm. The API never reads a user id from the body, query or path for authorization purposes.

**Installed app (outside Telegram).** Added on a phone's home screen the same frontend has no `initData`;
it signs in with a one-time code instead and then sends

```
Authorization: Bearer <session token>
```

The bot's `/login` command gives an allowed user a 6-digit code (10 minutes, single use);
`POST /api/auth/login` trades it for a random token; the token is the same Telegram account (cards,
settings and `is_allowed` unchanged) and lasts 180 days from its last use. Only SHA-256 hashes of codes and
tokens are stored (`login_codes`, `app_sessions`); wrong codes are capped at 10 a minute per API process.
Logic: `vocab_bot/services/app_auth.py`.

## Errors

```json
{ "error": "invalid_init_data", "message": "initData signature mismatch" }
```

| Status | `error` | When |
|---|---|---|
| 401 | `missing_auth` | No `Authorization` header or wrong scheme |
| 401 | `invalid_init_data` | Signature mismatch, malformed, or `auth_date` too old |
| 401 | `invalid_session` | Bearer token unknown, expired or signed out — the app asks for a new code |
| 401 | `invalid_code` | `POST /api/auth/login`: wrong or expired code |
| 429 | `too_many_attempts` | `POST /api/auth/login`: too many wrong codes in the last minute |
| 403 | `access_disabled` | Valid user, but `is_allowed = false` and not in `ADMIN_USER_IDS` |
| 404 | `card_not_found` | Card id does not exist **or** belongs to another user (same response — no enumeration) |
| 422 | `validation_error` | Body/query failed schema validation (FastAPI default, reshaped to this envelope) |

The frontend maps `error` codes to localized strings; `message` is for logs/devtools only.

## Endpoints

### `GET /api/me`

Current user and deployment facts the UI needs on boot.

```json
{
  "telegram_id": 123456789,
  "locale": "ru",
  "timezone": "Europe/Warsaw",
  "lang_pair": { "source": "PL", "target": "RU" },
  "due_count": 12,
  "short_review_interval_minutes": 10,
  "has_wordbank": true,
  "has_exercises": true,
  "push_key": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4..."
}
```

- `locale` — resolved with the existing `resolve_user_locale(user)` (`preferred_locale` → `language_code` →
  default), so the app shows the same language as the chat.
- `timezone` — IANA name or `"UTC"` when unset (mirrors `format_user_timezone`).
- `due_count` — number of cards with `next_review_at <= now` for this user.
- `has_wordbank` — the deployment has `WORDBANK_PATH`; the app shows its Wordbank tab only then.
- `has_exercises` — the deployment has `EXERCISES_PATH` (grammar tests); the app shows its Tests tab only then.
- `push_key` — the VAPID public key (base64url, `applicationServerKey`) when the deployment has
  `VAPID_PRIVATE_KEY`, else `null`; the installed app shows its Notifications switch only then.

### `GET /api/reviews/queue?limit=50&first=<card_id>`

Due cards for the current user, oldest due first. `limit` 1–100 (default 50). `first` is optional: if that card
is in the result it is moved to index 0 (the `?card=` deep link; currently unused since the consolidated
reminder opens the app root, but still supported).

```json
{
  "cards": [
    {
      "id": 42,
      "direction": "target",
      "prompt_text": "dom",
      "prompt_lang": "PL",
      "answer_text": "дом",
      "answer_lang": "RU",
      "repetition": 2,
      "interval_days": 6.0,
      "next_review_at": "2026-09-13T08:00:00Z",
      "previews": {
        "0": "2026-09-13T08:10:00Z",
        "2": "2026-09-17T08:00:00Z",
        "3": "2026-09-20T08:00:00Z",
        "5": "2026-09-29T08:00:00Z"
      }
    }
  ],
  "total_due": 12
}
```

- `direction` — `"source"` means the prompt is `target_text` and the user recalls `source_text`;
  `"target"` is the reverse. Chosen server-side per response from the card's `repetition` and the
  deployment's `NATIVE_LANG`: new cards prompt with the foreign word, well-known cards prompt with the
  native word, and in between the side is random, so the same card may get a different direction next
  time (README → "Review direction").
- `speak` — which face carries the pronunciation button: the one showing the foreign word (`"prompt"` or
  `"answer"`), or `null` when the deployment has no voice for that language or `TTS_PROVIDER=none`.
- `previews` — when each grade (by `quality`) would bring the card back, computed by the deployment's
  scheduler at queue time; the app shows them on the grade buttons. Under FSRS they come from an unfuzzed
  scheduler, so the real date can differ by a few percent.
- The answer is sent up-front on purpose: reviews are self-graded, and it avoids a round-trip on flip.
- `total_due` may exceed `len(cards)` when capped by `limit`.

### `POST /api/reviews/{card_id}/grade`

```json
{ "quality": 3 }
```

`quality` ∈ `{0, 2, 3, 5}` (Again / Hard / Good / Easy, on the SM-2 scale the API started with). Hard was
added with FSRS; app builds cached by Telegram from before it still send only 0/3/5, which stay valid.
Under `SCHEDULER=sm2`, Hard is scheduled exactly like Good.

```json
{
  "card_id": 42,
  "next_review_at": "2026-09-19T08:00:00Z",
  "interval_days": 6.0,
  "ease_factor": 2.5,
  "repetition": 3
}
```

Idempotency: not guaranteed — grading twice applies SM-2 twice. The client disables the buttons while the
request is in flight and never re-sends on success; since the app is the only review UI there is no second
grader to race against.

### `POST /api/reviews/{card_id}/known` / `DELETE /api/reviews/{card_id}/known`

"I know it": `POST` takes a card the user already knows (typically a wordbank word) out of reviews for good,
by setting `cards.known_at`; `DELETE` is the app's short-lived Undo and clears it again. No body.

```json
{ "card_id": 42, "known": true }
```

The card row is kept, so saving the same word again (chat or wordbank) cannot resurrect it — `upsert_card`
never touches an existing row's state. Its SRS fields are not modified, so after `DELETE` it is due exactly as
before. Known cards are excluded from the queue, `total_due`, `/api/me`'s `due_count` and the reminder poll.
Both calls are idempotent; `404 card_not_found` for a card that is not the user's.

### `GET /api/reviews/{card_id}/audio`

The card's foreign side spoken aloud (`audio/mpeg` with edge-tts): its first translation, without notes in
brackets. Synthesised once, then served from the disk cache; `Cache-Control: private, max-age=604800`.
The app fetches it with the usual `Authorization` header and plays it from a `blob:` URL (hence
`media-src 'self' blob:` in the CSP). Errors: `404 speech_disabled`, `404 card_not_found` (also when the
side has nothing speakable), `503 speech_unavailable` (provider down and nothing cached).

### `POST /api/translations`

Body `{ "text": "dom" }` (1–500 characters, trimmed) → `{ "id", "source_text", "source_lang", "target_lang",
"options": [...] }`. Same flow as a chat message: the direction is detected from the script
(`lang_detect.resolve_direction`), DeepL's variants are stored as a pending translation, and `id` names it.
Errors: `422 empty_text` / `validation_error`, `502 translation_failed` (DeepL error or unreachable; `message`
says why). A translation that is never saved stays pending, like an ignored chat reply.

### `POST /api/translations/{id}/save`

Body `{ "option_index": 1 }` (default 0) → `{ "source_text", "target_text", "source_lang", "target_lang",
"first_review_at" }` (ISO UTC). Saves through `TranslationService.save_pending_as_card`, so the card goes through
`canonical_sides` + `upsert` exactly as the chat's Save button (an existing card for the word gets the new
translation merged in). The pending translation is consumed. Errors: `404 translation_not_found` (already saved
or unknown).

### `POST /api/cards/import`

The raw word list file as the request body (the app sends the picked file as is, `Content-Type: text/csv`;
the type is not checked) → `{ "added", "existing", "skipped", "first_review_at" }`. Parsed by
`vocab_bot/word_csv.py` (one word and its translation per line, comma/semicolon/tab, either column order, a
header row skipped) and saved by `TranslationService.import_csv`: each pair through `canonical_sides`, then
`insert_if_missing`, or `upsert` when the user already has the card (`existing`: the translation merged in, the
schedule untouched). `skipped` counts lines that are not a word pair. Same import as sending a `.csv` to the bot.
Errors: `413 csv_too_large` (over 512 KB, refused from `Content-Length` before reading), `413 csv_too_many`
(over 1000 words), `422 csv_encoding` (not UTF-8/UTF-16), `422 csv_unreadable`, `422 csv_no_words`. nginx's
default `client_max_body_size` (1 MB) is above the limit, so no nginx change is needed.

### `GET /api/wordbank`

The deployment's wordbank (the files in `WORDBANK_PATH`, loaded by the API process too) as
`{ "books": [{ "title", "sections": [{ "title", "topics": [{ "number", "title", "word_count", "added_count" }] }] }] }`.
`title` is `""` for a file without books (the app names it "Topic dictionary"). `added_count` is how many of the
topic's words the user already has as cards (`WordbankService.topic_progress`: matched on the foreign word with
`same_word_key`, so a word typed in the chat counts). Errors: `404 wordbank_disabled`.

### `GET /api/wordbank/topics/{n}`

One topic with all its words: `{ "number", "title", "book", "section", "words": [{ "ru", "foreign", "in_cards" }],
"added_count" }`. `in_cards` says whether the user already has that word as a card (same match as `added_count`);
the app shows those ticked and locked. Errors: `404 wordbank_disabled`, `404 topic_not_found`.

### `POST /api/wordbank/topics/{n}`

Adds the topic's words, exactly as the chat's "Add all" button (`WordbankService.add_topic_words`: words the user
already has are skipped or enriched, never duplicated) → `{ "topic_title", "added", "skipped", "enriched",
"folded", "first_review_at" }`. Optional body `{ "words": ["dom", ...] }` (1–1000 `foreign` values from the
topic) adds only those: the app lets the user untick words; no body adds the whole topic (the chat has no
selection). `skipped` counts within the chosen words. Errors as above, plus `422 unknown_words` (a word that is
not in the topic) and `422 validation_error`.

### `GET /api/exercises`

Grammar tests: fill-in-the-gap exercises from the JSON files in `EXERCISES_PATH` (loaded by the API process
only; format and offline workflow in [../exercises.md](../exercises.md)), shared by every user of the
deployment, with this user's results:
`{ "exercises": [{ "id", "topic", "title", "gap_count", "runs", "best_score", "last_score",
"last_finished_at" }], "max_tries": 3 }`. Sorted by `topic`, then `id` (the app groups the list by topic);
`runs` counts finished runs, and the three result fields are `null` until there is one; scores count gaps. Errors: `404 exercises_disabled` (no `EXERCISES_PATH`).

### `GET /api/exercises/{id}`

One exercise **without its answers**: `{ "id", "topic", "title", "instructions", "items": [{ "parts", "gaps",
"hint" }], "gap_count", "max_tries" }`. An item is one sentence: `parts` is its text around the gaps (one more
part than gaps; base forms in brackets stay in the text) and `gaps` the gaps' indices, numbered across the
whole exercise from 0; `hint` is an optional base form shown after the sentence (or `null`). Errors: `404 exercises_disabled`, `404 exercise_not_found`.

### `POST /api/exercises/{id}/runs`

Starts a run (a row in `exercise_runs`) → `{ "run_id", "exercise_id", "total" }`. The app starts one each time
a test is opened; a run left unfinished stays unfinished and is not counted. Errors as above.

### `POST /api/exercises/runs/{run_id}/answers`

`{ "gap_index": 0, "answer": "zieloną herbatę" }` (1–200 characters). The server checks the answer
(`vocab_bot/exercises.py`: case, surrounding and repeated spaces and a trailing full stop are ignored;
diacritics are not, so `zielona herbate` is wrong), stores it in `exercise_answers`, and counts the tries
itself, so a reload cannot reset them →
`{ "gap_index", "correct", "status": "correct" | "retry" | "failed", "tries_used", "tries_left", "answer",
"finished", "score", "total" }`. `answer` (the expected spelling) is set once the gap is settled: right, or
wrong for the 3rd time (`failed`). When the last gap is settled `finished` is true and the run's `score` (gaps
right) is stored. Errors: `404 run_not_found` (unknown, or another user's), `404 gap_not_found`,
`409 gap_settled` (that gap, or the whole run, is already settled), `422 empty_answer`, `422 validation_error`.

### `GET /api/settings`, `PUT /api/settings`

`{ "locale", "locales": ["en", "ru"], "timezone" (null when never set: reminders use UTC), "reminders_per_day",
"daily_reminder_time" ("HH:MM", local: when the once-a-day reminder goes out, "09:00" unless the user picked
another), "reminder_options": [{ "value": 1, "times": ["09:00"] }, ...] }` (option 1 shows the user's own time).
`PUT` takes any of `locale`, `timezone`, `reminders_per_day`, `daily_reminder_time` and changes only those,
through the same `UserService` setters as `/locale`, `/timezone` and `/reminders` (the user row is shared, so
the bot follows too); `daily_reminder_time` is applied last and also sets `reminders_per_day` to 1. Every field
is validated before anything is written. Errors: `422 invalid_locale`, `422 invalid_timezone`,
`422 invalid_reminders`, `422 invalid_reminder_time`, `422 validation_error`.

### `PUT /api/push/subscription`, `DELETE /api/push/subscription`, `POST /api/push/test`

Notifications for the installed app (Web Push; `services/push.py`, `vocab_bot/webpush.py`). `PUT` takes the
browser's `PushSubscription.toJSON()` (`{ "endpoint", "keys": { "p256dh", "auth" } }`; `expirationTime` is
ignored) and stores it for the current user, keyed by endpoint, so a phone that signs in to another account
moves over → `204`. `DELETE` takes `{ "endpoint" }` and removes only the current user's row → `204`. `POST
/api/push/test` sends "Notifications work" to every device of the user → `{ "delivered": n }` (devices the
push services accepted it for). Only endpoints of the browser push services are accepted (FCM, Mozilla,
WNS, Apple; https, port 443), since the server POSTs to them. Errors: `404 push_disabled` (no
`VAPID_PRIVATE_KEY`), `422 invalid_subscription`, `422 validation_error`.

Reminders: when `due_poll` (bot process) finds a user due, it first tries their subscriptions; if at least
one device accepts, no Telegram message is sent, otherwise the usual one goes out. A `404`/`410` from a push
service deletes that subscription. A reminder's title ends in the pair (" · DE", `Settings.pair_label`) and
its tag is `due-<SOURCE>-<TARGET>`, so with one app for several pairs each pair's reminder replaces only its own.
The app re-sends its subscription on every start (`syncPush`), which
covers rotated endpoints and a changed VAPID key.

### `POST /api/auth/login` (no auth)

Body `{ "code": "123456" }` (spaces and dashes ignored) → `{ "token": "..." }`. Errors: `401 invalid_code`,
`429 too_many_attempts`.

### `POST /api/auth/logout`

Revokes the `Bearer` token it is sent with; `204` either way.

### `GET /api/manifest.webmanifest` (no auth)

The web app manifest (`application/manifest+json`). Served by the API, not as a static file, so the three
deployments sharing one frontend build install under their own names (`short_name` "Vocab DE": the
non-native language). `APP_NAME` in `.env` overrides both `name` and `short_name` (the site that serves one app
for every pair uses "Vocab"). Icons are static files in `webapp/public/`.

## Versioning

None for now; paths are `/api/...` without a version segment. If a breaking change is ever needed, add
`/api/v2/...` rather than mutating responses — an installed Mini App can be cached by the Telegram client.

## Not in MVP (reserved paths)

| Path | Phase |
|---|---|
| `GET /api/stats` | 2 — counts by state, due-per-day histogram, streak |
| `GET /api/cards`, `DELETE /api/cards/{id}` | 3 — browse/search/delete |
