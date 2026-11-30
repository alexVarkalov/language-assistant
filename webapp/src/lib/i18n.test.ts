import { describe, expect, it } from "vitest";

import { formatInterval } from "./i18n";

const MIN = 60_000;
const DAY = 24 * 60 * MIN;

describe("formatInterval", () => {
  it.each([
    [10 * MIN, "10m", "10 мин"],
    [20 * 1000, "1m", "1 мин"],
    [-5 * MIN, "1m", "1 мин"],
    [5 * 60 * MIN, "5h", "5 ч"],
    [2 * DAY, "2d", "2 д"],
    [29 * DAY, "29d", "29 д"],
    [59 * DAY, "2mo", "2 мес"],
    [400 * DAY, "1y", "1 г"],
  ])("formats %d ms", (ms, en, ru) => {
    expect(formatInterval(ms, "en")).toBe(en);
    expect(formatInterval(ms, "ru")).toBe(ru);
  });
});
