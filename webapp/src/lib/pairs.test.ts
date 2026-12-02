import { describe, expect, it, vi } from "vitest";

import type { FetchLike } from "./api";
import { loadPairs, parsePairs, SINGLE } from "./pairs";

describe("pairs", () => {
  it("reads the pairs the site lists", () => {
    expect(
      parsePairs({
        pairs: [
          { id: "pl", api: "/api", label: "PL", bot: "vocab_pl_bot" },
          { id: "de", api: "/de/api", label: "DE" },
        ],
      }),
    ).toEqual([
      { id: "pl", api: "/api", label: "PL", bot: "vocab_pl_bot" },
      { id: "de", api: "/de/api", label: "DE", bot: null },
    ]);
  });

  it("skips entries it would not send requests to", () => {
    const pairs = parsePairs({
      pairs: [
        { id: "x", api: "https://evil.example.com/api" },
        { id: "y", api: "/../api" },
        { id: "Bad id", api: "/b/api" },
        { id: "en", api: "/en/api", bot: "@not a bot" },
        { id: "en", api: "/other/api" },
      ],
    });
    expect(pairs).toEqual([{ id: "en", api: "/en/api", label: "EN", bot: null }]);
  });

  it("falls back to the site's own API", () => {
    expect(parsePairs(null)).toEqual([SINGLE]);
    expect(parsePairs({ pairs: [] })).toEqual([SINGLE]);
    expect(parsePairs("<html>")).toEqual([SINGLE]);
  });

  it("treats the SPA fallback page and network errors as a plain site", async () => {
    const html = vi.fn<FetchLike>().mockResolvedValue(new Response("<!doctype html>", { status: 200 }));
    expect(await loadPairs(html)).toEqual([SINGLE]);
    const offline = vi.fn<FetchLike>().mockRejectedValue(new TypeError("offline"));
    expect(await loadPairs(offline)).toEqual([SINGLE]);
  });
});
