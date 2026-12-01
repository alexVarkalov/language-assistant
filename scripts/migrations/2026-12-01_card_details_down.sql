-- Reverses the 2026-12-01 wordbank-details migration (vocab_bot/db.py adds both columns on start).
--
-- Order matters: first deploy a build without `CardRecord.details` / `source_ref` (the ORM selects every
-- mapped column, so the current code fails without them), then run this, e.g.
--   psql "$DATABASE_URL" -f scripts/migrations/2026-12-01_card_details_down.sql
-- Only these two columns are dropped: card texts, schedules (SM-2 and FSRS) and review_logs are untouched.
-- The Goethe cards themselves stay; they just lose their grammar/example.
ALTER TABLE cards DROP COLUMN IF EXISTS details;
ALTER TABLE cards DROP COLUMN IF EXISTS source_ref;
