import { describe, expect, it } from "vitest";

import { browserLocale, clearToken, loadToken, saveToken } from "./session";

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
    expect(loadToken(storage)).toBeNull();
    saveToken("tok", storage);
    expect(loadToken(storage)).toBe("tok");
    clearToken(storage);
    expect(loadToken(storage)).toBeNull();
  });

  it("survives storage that throws", () => {
    expect(() => saveToken("tok", broken)).not.toThrow();
    expect(loadToken(broken)).toBeNull();
    expect(() => clearToken(broken)).not.toThrow();
  });

  it("works without storage at all", () => {
    expect(loadToken(null)).toBeNull();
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
