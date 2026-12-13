import type {
  CsvImportResult,
  ErrorBody,
  Exercise,
  ExerciseAnswerResult,
  ExerciseList,
  ExerciseRunStart,
  GradeResponse,
  KnownResponse,
  LoginResponse,
  Me,
  PushSubscriptionBody,
  PushTestResult,
  Quality,
  QueueResponse,
  SavedCard,
  SettingsUpdate,
  Translation,
  UserSettings,
  Wordbank,
  WordbankAddResult,
  WordbankTopic,
} from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface Api {
  me(): Promise<Me>;
  queue(limit?: number, first?: number | null): Promise<QueueResponse>;
  grade(cardId: number, quality: Quality): Promise<GradeResponse>;
  markKnown(cardId: number): Promise<KnownResponse>;
  unmarkKnown(cardId: number): Promise<KnownResponse>;
  audio(cardId: number): Promise<Blob>;
  translate(text: string): Promise<Translation>;
  saveTranslation(translationId: string, optionIndex: number): Promise<SavedCard>;
  // A word list file (CSV, a Quizlet export) sent as is: every line a card.
  importCsv(file: Blob): Promise<CsvImportResult>;
  wordbank(): Promise<Wordbank>;
  wordbankTopic(topicNumber: number): Promise<WordbankTopic>;
  // `words`: the foreign sides of the ticked words; without it the whole topic is added.
  addWordbankTopic(topicNumber: number, words?: string[]): Promise<WordbankAddResult>;
  exercises(): Promise<ExerciseList>;
  exercise(id: string): Promise<Exercise>;
  startExercise(id: string): Promise<ExerciseRunStart>;
  answerExercise(runId: number, gapIndex: number, answer: string): Promise<ExerciseAnswerResult>;
  settings(): Promise<UserSettings>;
  updateSettings(update: SettingsUpdate): Promise<UserSettings>;
  subscribePush(subscription: PushSubscriptionBody): Promise<void>;
  unsubscribePush(endpoint: string): Promise<void>;
  testPush(): Promise<PushTestResult>;
  logout(): Promise<void>;
}

// The Authorization header: inside Telegram the signed initData, in the installed app the bearer token
// it got for a /login code.
export function tmaAuth(initData: string): string {
  return `tma ${initData}`;
}

export function bearerAuth(token: string): string {
  return `Bearer ${token}`;
}

async function request<T>(fetchImpl: FetchLike, authorization: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await send(fetchImpl, authorization, path, init);
  return (await response.json()) as T;
}

// Audio needs the Authorization header too, so it is fetched (not an <audio src>) and played from a Blob.
async function requestBlob(fetchImpl: FetchLike, authorization: string, path: string): Promise<Blob> {
  const response = await send(fetchImpl, authorization, path);
  return await response.blob();
}

async function send(
  fetchImpl: FetchLike,
  authorization: string | null,
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (authorization !== null) headers.set("Authorization", authorization);
  if (init.body !== undefined && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const options: RequestInit = { ...init, headers };

  let response: Response;
  try {
    response = await fetchImpl(path, options);
  } catch {
    // One retry for transient network failures (e.g. webview waking up); grades are
    // never retried after a response was received, so a double POST cannot happen here.
    // (Marking a card known is idempotent anyway.)
    response = await fetchImpl(path, options);
  }

  if (!response.ok) {
    let body: Partial<ErrorBody> = {};
    try {
      body = (await response.json()) as ErrorBody;
    } catch {
      // non-JSON error page (nginx, etc.)
    }
    throw new ApiError(response.status, body.error ?? `http_${response.status}`, body.message ?? response.statusText);
  }
  return response;
}

// Paths below are written as "/api/..."; a language pair served under another base ("/de/api", the
// one-app-for-all-pairs site, lib/pairs.ts) gets them rewritten here.
function under(base: string, fetchImpl: FetchLike): FetchLike {
  if (base === "/api") return fetchImpl;
  return (input, init) => fetchImpl(input.startsWith("/api/") ? base + input.slice("/api".length) : input, init);
}

// Trades a one-time code from the bot's /login for a session token (no Authorization header yet).
export async function login(
  code: string,
  fetchImpl: FetchLike = (i, o) => fetch(i, o),
  base = "/api",
): Promise<string> {
  const response = await send(under(base, fetchImpl), null, "/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
  return ((await response.json()) as LoginResponse).token;
}

export function createApi(authorization: string, fetchImpl: FetchLike = (i, o) => fetch(i, o), base = "/api"): Api {
  fetchImpl = under(base, fetchImpl);
  return {
    me: () => request<Me>(fetchImpl, authorization, "/api/me"),
    queue: (limit = 50, first = null) => {
      const params = new URLSearchParams({ limit: String(limit) });
      if (first !== null) params.set("first", String(first));
      return request<QueueResponse>(fetchImpl, authorization, `/api/reviews/queue?${params}`);
    },
    grade: (cardId, quality) =>
      request<GradeResponse>(fetchImpl, authorization, `/api/reviews/${cardId}/grade`, {
        method: "POST",
        body: JSON.stringify({ quality }),
      }),
    markKnown: (cardId) =>
      request<KnownResponse>(fetchImpl, authorization, `/api/reviews/${cardId}/known`, { method: "POST" }),
    unmarkKnown: (cardId) =>
      request<KnownResponse>(fetchImpl, authorization, `/api/reviews/${cardId}/known`, { method: "DELETE" }),
    audio: (cardId) => requestBlob(fetchImpl, authorization, `/api/reviews/${cardId}/audio`),
    translate: (text) =>
      request<Translation>(fetchImpl, authorization, "/api/translations", {
        method: "POST",
        body: JSON.stringify({ text }),
      }),
    saveTranslation: (translationId, optionIndex) =>
      request<SavedCard>(fetchImpl, authorization, `/api/translations/${encodeURIComponent(translationId)}/save`, {
        method: "POST",
        body: JSON.stringify({ option_index: optionIndex }),
      }),
    importCsv: (file) =>
      request<CsvImportResult>(fetchImpl, authorization, "/api/cards/import", {
        method: "POST",
        headers: { "Content-Type": "text/csv" },
        body: file,
      }),
    wordbank: () => request<Wordbank>(fetchImpl, authorization, "/api/wordbank"),
    wordbankTopic: (topicNumber) => request<WordbankTopic>(fetchImpl, authorization, `/api/wordbank/topics/${topicNumber}`),
    addWordbankTopic: (topicNumber, words) =>
      request<WordbankAddResult>(fetchImpl, authorization, `/api/wordbank/topics/${topicNumber}`, {
        method: "POST",
        ...(words === undefined ? {} : { body: JSON.stringify({ words }) }),
      }),
    exercises: () => request<ExerciseList>(fetchImpl, authorization, "/api/exercises"),
    exercise: (id) => request<Exercise>(fetchImpl, authorization, `/api/exercises/${encodeURIComponent(id)}`),
    startExercise: (id) =>
      request<ExerciseRunStart>(fetchImpl, authorization, `/api/exercises/${encodeURIComponent(id)}/runs`, {
        method: "POST",
      }),
    answerExercise: (runId, gapIndex, answer) =>
      request<ExerciseAnswerResult>(fetchImpl, authorization, `/api/exercises/runs/${runId}/answers`, {
        method: "POST",
        body: JSON.stringify({ gap_index: gapIndex, answer }),
      }),
    settings: () => request<UserSettings>(fetchImpl, authorization, "/api/settings"),
    updateSettings: (update) =>
      request<UserSettings>(fetchImpl, authorization, "/api/settings", { method: "PUT", body: JSON.stringify(update) }),
    subscribePush: async (subscription) => {
      await send(fetchImpl, authorization, "/api/push/subscription", {
        method: "PUT",
        body: JSON.stringify(subscription),
      });
    },
    unsubscribePush: async (endpoint) => {
      await send(fetchImpl, authorization, "/api/push/subscription", {
        method: "DELETE",
        body: JSON.stringify({ endpoint }),
      });
    },
    testPush: () => request<PushTestResult>(fetchImpl, authorization, "/api/push/test", { method: "POST" }),
    logout: async () => {
      await send(fetchImpl, authorization, "/api/auth/logout", { method: "POST" });
    },
  };
}
