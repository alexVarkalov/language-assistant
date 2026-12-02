import { describe, expect, it } from "vitest";

import { badgeTag, keyBytes, pushSupported, sameKey } from "./push";

// A real VAPID public key: 65 bytes, uncompressed P-256 point (starts with 0x04).
const KEY = "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM";

describe("push", () => {
  it("decodes the server key for pushManager.subscribe()", () => {
    const bytes = keyBytes(KEY);
    expect(bytes.length).toBe(65);
    expect(bytes[0]).toBe(4);
  });

  it("tells whether a subscription was made with the server's key", () => {
    expect(sameKey(keyBytes(KEY).buffer, KEY)).toBe(true);
    const other = keyBytes(KEY);
    other[10] = other[10]! ^ 1;
    expect(sameKey(other.buffer, KEY)).toBe(false);
    expect(sameKey(null, KEY)).toBe(false);
  });

  it("keys the badge count like the server tags the pair's reminder", () => {
    expect(badgeTag({ source: "RU", target: "DE" })).toBe("due-RU-DE");
  });

  it("is unsupported outside a browser", () => {
    expect(pushSupported()).toBe(false);
  });
});
