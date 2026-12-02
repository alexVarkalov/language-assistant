import type { Locale } from "./types";

// The installed app's sign-in tokens, one per language pair (keyed by the pair's API base; "/api" keeps the
// key the app used before there were several), and which pair was open last. Storage can be unavailable
// (private mode, cleared site data), so every access is guarded: without it the app asks for a code again.
const TOKEN_KEY = "vocab.session";
const PAIR_KEY = "vocab.pair";

function tokenKey(api: string): string {
  return api === "/api" ? TOKEN_KEY : `${TOKEN_KEY}:${api}`;
}

export function loadToken(api = "/api", storage: Storage | null = safeStorage()): string | null {
  return read(storage, tokenKey(api));
}

export function saveToken(token: string, api = "/api", storage: Storage | null = safeStorage()): void {
  write(storage, tokenKey(api), token);
}

export function clearToken(api = "/api", storage: Storage | null = safeStorage()): void {
  write(storage, tokenKey(api), null);
}

export function loadPairChoice(storage: Storage | null = safeStorage()): string | null {
  return read(storage, PAIR_KEY);
}

export function savePairChoice(id: string, storage: Storage | null = safeStorage()): void {
  write(storage, PAIR_KEY, id);
}

function read(storage: Storage | null, key: string): string | null {
  try {
    return storage?.getItem(key) || null;
  } catch {
    return null;
  }
}

function write(storage: Storage | null, key: string, value: string | null): void {
  try {
    if (value === null) storage?.removeItem(key);
    else storage?.setItem(key, value);
  } catch {
    // not persisted: the user signs in again next time
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

// Before /api/me answers there is no user locale; the browser's language is the best guess.
export function browserLocale(languages: readonly string[] = globalThis.navigator?.languages ?? []): Locale {
  return languages.some((lang) => lang.toLowerCase().startsWith("ru")) ? "ru" : "en";
}
