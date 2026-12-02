import { describe, expect, it } from "vitest";

import { browserLocale, clearToken, loadPairChoice, loadToken, savePairChoice, saveToken } from "./session";

class MemoryStorage implements Storage {
  private items = new Map<string, string>();
  get length(): number {
    return this.items.size;
  }
  clear(): void {
    this.items.clear();
  }
  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }
  key(index: number): string | null {
    return [...this.items.keys()][index] ?? null;
  }
  removeItem(key: string): void {
    this.items.delete(key);
  }
  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }
}

const broken = {
  getItem: () => {
    throw new Error("denied");
  },
  setItem: () => {
    throw new Error("denied");
  },
  removeItem: () => {
    throw new Error("denied");
  },
} as unknown as Storage;

describe("session token", () => {
  it("round-trips through storage", () => {
    const storage = new MemoryStorage();
    expect(loadToken("/api", storage)).toBeNull();
    saveToken("tok", "/api", storage);
    expect(loadToken("/api", storage)).toBe("tok");
    clearToken("/api", storage);
    expect(loadToken("/api", storage)).toBeNull();
  });

  it("keeps one token per language pair, the first under the key older builds used", () => {
    const storage = new MemoryStorage();
    saveToken("pl", "/api", storage);
    saveToken("de", "/de/api", storage);
    expect(storage.getItem("vocab.session")).toBe("pl");
    expect(loadToken("/de/api", storage)).toBe("de");
    clearToken("/de/api", storage);
    expect(loadToken("/api", storage)).toBe("pl");
    expect(loadToken("/de/api", storage)).toBeNull();
  });

  it("remembers the open pair", () => {
    const storage = new MemoryStorage();
    expect(loadPairChoice(storage)).toBeNull();
    savePairChoice("de", storage);
    expect(loadPairChoice(storage)).toBe("de");
  });

  it("survives storage that throws", () => {
    expect(() => saveToken("tok", "/api", broken)).not.toThrow();
    expect(loadToken("/api", broken)).toBeNull();
    expect(() => clearToken("/api", broken)).not.toThrow();
  });

  it("works without storage at all", () => {
    expect(loadToken("/api", null)).toBeNull();
  });
});

describe("browserLocale", () => {
  it("picks Russian when the browser lists it", () => {
    expect(browserLocale(["de-DE", "ru-RU"])).toBe("ru");
  });

  it("falls back to English", () => {
    expect(browserLocale(["de-DE"])).toBe("en");
    expect(browserLocale([])).toBe("en");
  });
});
