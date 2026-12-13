# Telegram Mini App — planning docs

A Telegram Mini App (Web App) that opens full-screen inside Telegram and is the bot's UI for
spaced-repetition reviews (and, later, stats and card management). Since 2026-09-14 it is the **only** place
cards are reviewed: the chat keeps translation, saving and the wordbank, and sends one consolidated
"N cards to review → Open app" reminder per user.

`architecture.md` and `implementation-plan.md` are the original design documents (2026-09-13); each carries a
banner listing what has since been superseded. `api.md` and `deployment.md` are kept current.

| Doc | What it covers |
|---|---|
| [architecture.md](architecture.md) | Components, how the Mini App fits the 4-layer stack, auth, data flow, config, code layout |
| [api.md](api.md) | HTTP API contract between the Svelte frontend and the `webapi` backend |
| [implementation-plan.md](implementation-plan.md) | MVP task breakdown by layer (persistence → repository → service → webapi → bot → frontend), tests, acceptance criteria, later phases |
| [deployment.md](deployment.md) | VPS deployment: nginx + TLS, systemd units, Postgres, BotFather setup, migrating off the Raspberry Pi |

## Status (2026-09-13)

| Phase 1 step | State |
|---|---|
| 1–5 backend (`persistence` → `webapi/`, bot integration behind `WEBAPP_URL`) | **Done.** 215 pytest tests + `pre-commit` green; live smoke test over real uvicorn/HTTP (auth 401/403, queue, grade, 404, 422) passed with an in-memory `Database` stand-in. |
| 6 frontend (`webapp/`, Svelte 5 + Vite) | **Done.** `npm test` (14 vitest), `npm run check` (0 errors/warnings), `npm run build` (≈40 kB JS, 15 kB gzip). |
| 7 deployment | **Done (2026-09-14).** DigitalOcean Droplet per [deployment.md](deployment.md); verified inside the Telegram client and against real PostgreSQL. |

### Since the MVP (2026-09-14)

- Consolidated due reminder (`DueNotificationService`), replacing the per-card chat notification. Since
  2026-09-17 each user picks 1, 2 or 3 reminders a day (`/reminders`, `/menu`), sent at local-time slots
  (since 2026-12-02 the once-a-day one at the user's own time: `/reminders 08:30`, Settings in the app)
  instead of the earlier global cool-down (`DUE_NOTIFY_COOLDOWN_MINUTES` was removed).
- Chat review flow removed (`reveal:`/`grade:` callbacks, typed guesses, `awaiting_grade` handling);
  `WEBAPP_URL` is mandatory.
- Frontend: each card mounts fresh (`{#key card.id}`) so the previous card's un-flip never shows the next answer.
- A second deployment (RU↔EN) runs on the same host — see "Second language pair" in deployment.md.

## Installed app (PWA), 2026-12-01

The same frontend can be added to a phone's home screen and used **without Telegram**, by the owner and the
people they allow. Not meant for app stores (the wordbanks are copyrighted; Edge TTS and the DeepL free tier
are fine only for personal use), so no Capacitor/native build, no e-mail accounts, no Sign in with Apple.

- **Sign-in**: bot `/login` → 6-digit one-time code → `POST /api/auth/login` → bearer token (see
  [api.md](api.md) § Authentication). A magic link was rejected because an installed iOS web app does not share
  storage with Safari; the Telegram Login Widget because popups are unreliable in standalone mode.
- **One app for all pairs** (2026-12-02): each deployment keeps its own bot, API and database, but one site
  proxies the others under `/<id>/api` and lists them in `/pairs.json` (nginx; [deployment.md](deployment.md)
  § "One app for all pairs"). The installed app there signs in to each pair separately (a token per API base,
  `lib/session.ts`), shows a PL / EN / DE switcher with due counts once signed in to two, offers the next pair
  with due cards on "all done", and lists all pairs under Settings → Languages. Other sites, and every Mini App
  inside Telegram, keep one pair. The manifest (`GET /api/manifest.webmanifest`) names the app "Vocab DE"
  etc., or `APP_NAME`. Still no multi-pair backend.
- **Frontend rule**: `App.svelte` boots in Telegram mode when `initData` is non-empty, otherwise in installed
  mode (token in `localStorage` via `lib/session.ts`, `Login` screen, Refresh/Sign out on `Done`, queue
  reloaded on `visibilitychange`). Signed-in screens sit above a bottom tab bar (`App.svelte`, sticky, so it
  stays on screen over a long wordbank topic); the tab panes
  stay mounted and are only hidden, so a review in progress or a typed word survives a switch, and the queue
  is reloaded *quietly* (`loadQueue(true)`, no loading screen) when coming back to an "all done" Review tab. Tabs that
  fetch their own data get an `active` prop and load when first shown (Wordbank and Tests: then refresh their progress quietly;
  Settings: reload each time, since the bot's `/menu` may have changed them).
  Every new screen must work in both modes; `createApi()` takes the full
  `Authorization` value (`tmaAuth()` / `bearerAuth()`), so API calls are mode-agnostic.
- **Service worker only for notifications** (`webapp/public/sw.js`, phase 4): it handles `push` and
  `notificationclick` and has **no `fetch` handler and no cache**, so builds can never go stale. It is
  registered only in installed mode (`lib/push.ts`, `updateViaCache: "none"` because nginx caches `*.js` for
  30 days); Telegram's webview never gets one. Do not add offline caching to it without a cache-busting
  strategy.
- **Notifications** (phase 4): Settings → Notifications (installed mode, only when `/api/me` gives a `push_key`)
  subscribes the browser and `PUT`s it to `/api/push/subscription`. While a user has a device that accepts
  pushes, reminders go there **instead of** Telegram; when none does (all expired, push service down), Telegram
  again. Sign out (or a lost session) unsubscribes the device first. iPhone: iOS 16.4+, and only from the
  Home Screen app, not Safari. Per deployment `VAPID_PRIVATE_KEY` in `.env` (`scripts/generate_vapid_key.py`).

| Phase | Scope | State |
|---|---|---|
| 1 | `/login` codes, bearer sessions, manifest + icons, login screen, dark-mode fallbacks, safe areas | **Shipped** (`0fe5005`, fix `8cd476a`), all three bots |
| 2 | Translate + save in the app: `POST /api/translations`, `POST /api/translations/{id}/save` (the chat's pending flow, so `canonical_sides` + `upsert` as before), `Add` screen, bottom tab bar (Review / Add) in both modes | **Done**, 2026-12-02 |
| 3 | Wordbank + settings: `GET /api/wordbank` (books → sections → topics, with per-topic progress), `GET`/`POST /api/wordbank/topics/{n}` (existing `WordbankService`), `GET/PUT /api/settings` (language, reminders per day, time zone); `Words` and `Settings` tabs (Wordbank only when `/api/me` says `has_wordbank`); Sign out also on Settings; then a topic's words can be ticked one by one (`in_cards`, optional `words` body; Select all / Clear all); then an own time for the once-a-day reminder (`daily_reminder_time`, a time field under "Once a day") | **Done**, 2026-12-02 |
| 4 | Web Push: `VAPID_PRIVATE_KEY`, `push_subscriptions` table, `PUT`/`DELETE /api/push/subscription`, `POST /api/push/test`, `sw.js`, Settings → Notifications; `due_poll` pushes first and falls back to Telegram | **Done**, 2026-12-02 |
| 5 | One app for all pairs: `/pairs.json` + proxied APIs, per-pair tokens, switcher, Settings → Languages; one VAPID key for all pairs, per-pair reminder tag and title, badge summed over pairs; `APP_NAME` | **Done**, 2026-12-02 |
| 6 | Grammar tests: `EXERCISES_PATH` (JSON files made offline from screenshots, one topic per folder via a Message Batches import, [../exercises.md](../exercises.md)), `exercise_runs`/`exercise_answers` tables, `GET /api/exercises`, `GET /api/exercises/{id}`, `POST /api/exercises/{id}/runs`, `POST /api/exercises/runs/{run_id}/answers`; `Tests` tab (only when `/api/me` says `has_exercises`): topics, then their exercises; sentences with one or more inline gaps, 3 tries per gap checked by the server, answer revealed after the third miss, score at the end, best score in the list | **Done**, 2026-12-13 |
| 7 | Word list import: "Import a word list (CSV)" at the bottom of the `Add` tab picks a file and sends it to `POST /api/cards/import` (a Quizlet export works); the button reads "Importing…" while it uploads, and the result (cards added / already there / lines skipped, or "Nothing new" when the file only had known words) or the error appears right under it, so it is seen where the user tapped. Same import as sending a `.csv` to the bot | **Done**, 2026-12-13 |

Users without notifications on keep getting Telegram reminders; their "Open in app" button opens the Mini App, not the installed app.

## Decisions (2026-09-13)

| Decision | Choice | Why / alternatives considered |
|---|---|---|
| Frontend stack | **Svelte 5 + Vite**, TypeScript | Small bundle, no boilerplate, good for card flip/swipe animations. Vanilla JS rejected as too verbose for 3–4 screens; React rejected as overkill. |
| Backend API | **FastAPI + uvicorn**, new package `vocab_bot/webapi/` | Async, pydantic schemas map 1:1 onto the frozen dataclasses in `persistence/types.py`. Same repo, same `Settings`, same services. |
| Process model | **Separate process** (`vocab-bot-api` entry point), not embedded in the bot's asyncio loop | Avoids fighting `Application.run_polling()`; bot and API can be restarted independently. Both connect to the same Postgres. |
| Hosting | **Dedicated VPS** | Telegram requires a public HTTPS URL for `web_app` buttons. The home Raspberry Pi has no public HTTPS; a tunnel was rejected in favour of a VPS. Recommended: move the whole stack (bot + Postgres + API + nginx) to the VPS — see [deployment.md](deployment.md) for the split-host alternative. |
| Auth | Telegram `initData` HMAC validation on every request | No passwords/tokens to manage; the trusted `telegram_id` comes from Telegram's signature, never from the client. *(2026-12-01: the installed app adds bearer sessions from `/login` codes — see "Installed app" above.)* |
| MVP scope | **Due-card review only** (flip + Again/Good/Easy) | Biggest UX win for least code. Stats, card management, wordbank search and in-app translation are later phases. |
| Frontend/API origin | Same origin: nginx serves `webapp/dist` at `/` and proxies `/api/` to uvicorn | No CORS, one TLS cert, one domain. |

## Non-goals (for now)

- ~~Replacing the chat flow.~~ Reversed on 2026-09-14: chat reviews were removed, the app is the only review UI
  and `WEBAPP_URL` is mandatory. Translation/saving/wordbank stay in chat.
- Per-user language pair selection — still one deployment per pair.
- Real-time sync between an open Mini App and chat messages (see "Known limitations" in
  [architecture.md](architecture.md)).
