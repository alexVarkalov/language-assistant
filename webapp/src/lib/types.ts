export type Locale = "en" | "ru";
export type Direction = "source" | "target";
// Again / Hard / Good / Easy, on the SM-2 scale the API has always used.
export type Quality = 0 | 2 | 3 | 5;

export interface LangPair {
  source: string;
  target: string;
}

export interface Me {
  telegram_id: number;
  locale: Locale;
  timezone: string;
  lang_pair: LangPair;
  due_count: number;
  short_review_interval_minutes: number;
  // Whether this deployment has a wordbank (the Words tab); absent on servers older than the app.
  has_wordbank?: boolean;
  // Whether this deployment has grammar tests (the Tests tab); absent on older servers.
  has_exercises?: boolean;
  // VAPID public key when the deployment sends notifications to the installed app; absent/null = none.
  push_key?: string | null;
}

export interface PushSubscriptionBody {
  endpoint: string;
  keys: { p256dh: string; auth: string };
}

export interface PushTestResult {
  delivered: number;
}

export interface QueueCard {
  id: number;
  direction: Direction;
  prompt_text: string;
  prompt_lang: string;
  answer_text: string;
  answer_lang: string;
  repetition: number;
  interval_days: number;
  next_review_at: string;
  // When each grade would bring the card back, keyed by quality ("0" | "2" | "3" | "5"), ISO UTC.
  // Optional: a server older than the app does not send it.
  previews?: Partial<Record<`${Quality}`, string>>;
  // Which face carries the pronunciation button (its word is the foreign one); absent/null = no audio.
  speak?: "prompt" | "answer" | null;
  // Grammar and an example for the back (wordbank cards that have them); absent/null otherwise.
  details?: CardDetails | null;
}

export interface CardDetails {
  grammar?: string | null; // "die Äpfel" / "fährt ab · fuhr ab · ist abgefahren"
  example?: string | null;
  example_translation?: string | null;
  regional?: string | null; // "(D) → A, CH: Matura"
}

export interface QueueResponse {
  cards: QueueCard[];
  total_due: number;
}

export interface GradeResponse {
  card_id: number;
  next_review_at: string;
  interval_days: number;
  ease_factor: number;
  repetition: number;
}

export interface KnownResponse {
  card_id: number;
  known: boolean;
}

export interface LoginResponse {
  token: string;
}

// A translation waiting to be saved (POST /api/translations); `id` is passed back to save an option.
export interface Translation {
  id: string;
  source_text: string;
  source_lang: string;
  target_lang: string;
  options: string[];
}

export interface SavedCard {
  source_text: string;
  target_text: string;
  source_lang: string;
  target_lang: string;
  first_review_at: string;
}

export interface WordbankTopicSummary {
  number: number;
  title: string;
  word_count: number;
  added_count: number; // words of the topic the user already has as cards
}

export interface WordbankSection {
  title: string;
  topics: WordbankTopicSummary[];
}

export interface WordbankBook {
  title: string; // "" for a wordbank without books
  sections: WordbankSection[];
}

export interface Wordbank {
  books: WordbankBook[];
}

export interface WordbankTopic {
  number: number;
  title: string;
  book: string;
  section: string;
  words: { ru: string; foreign: string; in_cards: boolean }[]; // in_cards: the user already has it
  added_count: number;
}

export interface CsvImportResult {
  added: number;
  existing: number; // words the user already had a card for
  skipped: number; // lines that were not a word pair
  first_review_at: string;
}

export interface WordbankAddResult {
  topic_title: string;
  added: number;
  skipped: number;
  enriched: number; // cards the user already had that got grammar/examples
  folded: number; // words added to another card as a further answer
  first_review_at: string;
}

export interface ReminderOption {
  value: number;
  times: string[];
}

export interface UserSettings {
  locale: Locale;
  locales: Locale[];
  timezone: string | null; // null: never set, reminders use UTC
  reminders_per_day: number;
  daily_reminder_time: string; // "HH:MM", local: the once-a-day reminder (default or the user's own)
  reminder_options: ReminderOption[];
}

// daily_reminder_time also switches to one reminder a day.
export type SettingsUpdate = Partial<
  Pick<UserSettings, "locale" | "timezone" | "reminders_per_day" | "daily_reminder_time">
>;

// Grammar tests (Tests tab): fill-in-the-gap exercises; answers are checked by the server, never sent ahead.
export interface ExerciseSummary {
  id: string;
  topic: string;
  title: string;
  gap_count: number;
  runs: number; // finished runs by this user
  best_score: number | null;
  last_score: number | null;
  last_finished_at: string | null;
}

export interface ExerciseList {
  exercises: ExerciseSummary[];
  max_tries: number;
}

// One sentence: parts[0] gap[0] parts[1] gap[1] ... parts[n]; `gaps` holds each gap's index in the exercise.
export interface ExerciseItem {
  parts: string[];
  gaps: number[];
  hint: string | null; // a base form shown after the sentence (most are inline in `parts`)
}

export interface Exercise {
  id: string;
  topic: string;
  title: string;
  instructions: string | null;
  items: ExerciseItem[];
  gap_count: number;
  max_tries: number;
}

export interface ExerciseRunStart {
  run_id: number;
  exercise_id: string;
  total: number;
}

export interface ExerciseAnswerResult {
  gap_index: number;
  correct: boolean;
  status: "correct" | "retry" | "failed";
  tries_used: number;
  tries_left: number;
  answer: string | null; // the expected answer, once the item is settled
  finished: boolean;
  score: number;
  total: number;
}

export interface ErrorBody {
  error: string;
  message: string;
}
