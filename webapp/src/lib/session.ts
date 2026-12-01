import type { Locale } from "./types";

// The installed app's sign-in token. Storage can be unavailable (private mode, cleared site data), so
// every access is guarded: without it the app simply asks for a /login code again.
const TOKEN_KEY = "vocab.session";

export function loadToken(storage: Storage | null = safeStorage()): string | null {
  try {
    return storage?.getItem(TOKEN_KEY) || null;
  } catch {
    return null;
  }
}

export function saveToken(token: string, storage: Storage | null = safeStorage()): void {
  try {
    storage?.setItem(TOKEN_KEY, token);
  } catch {
    // not persisted: the user signs in again next time
  }
}

export function clearToken(storage: Storage | null = safeStorage()): void {
  try {
    storage?.removeItem(TOKEN_KEY);
  } catch {
    // nothing to clear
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
