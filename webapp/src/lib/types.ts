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

export interface ErrorBody {
  error: string;
  message: string;
}
