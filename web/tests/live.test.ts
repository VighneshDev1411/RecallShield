import { describe, expect, it } from "@jest/globals";
import { isRecent, secondsAgo } from "@/lib/format";
import { shouldAnnounce } from "@/lib/session";
import { clampFraction, expectedChannels, traceStages } from "@/lib/trace";
import type { SearchResponse } from "@/lib/types";
import { easeOutCubic } from "@/lib/useCountUp";

describe("live alerts", () => {
  it("announces only when the unread count goes up after the first check", () => {
    expect(shouldAnnounce(null, 3)).toBe(false);
    expect(shouldAnnounce(2, 2)).toBe(false);
    expect(shouldAnnounce(3, 2)).toBe(false);
    expect(shouldAnnounce(2, 3)).toBe(true);
  });

  it("describes how long ago data was checked", () => {
    const now = new Date("2026-12-04T10:00:10Z").getTime();
    expect(secondsAgo(null, now)).toBe("connecting…");
    expect(secondsAgo(new Date("2026-12-04T10:00:09.5Z"), now)).toBe("just now");
    expect(secondsAgo(new Date("2026-12-04T09:59:58Z"), now)).toBe("12s ago");
  });

  it("flags notices from the last two weeks as new", () => {
    const now = new Date("2026-12-04T00:00:00Z").getTime();
    expect(isRecent("2026-11-25", now)).toBe(true);
    expect(isRecent("2026-11-01", now)).toBe(false);
    expect(isRecent(null, now)).toBe(false);
    expect(isRecent("not-a-date", now)).toBe(false);
  });
});

describe("search pipeline", () => {
  it("predicts which channels a search will use", () => {
    expect(expectedChannels("describe", false, false)).toEqual(["dense", "sparse"]);
    expect(expectedChannels("identifier", false, true)).toEqual(["exact", "dense", "sparse"]);
    expect(expectedChannels("photo", true, false)).toEqual(["vision", "dense", "sparse"]);
    expect(expectedChannels("describe", true, false)).toEqual(["dense", "sparse"]);
  });

  it("turns server timings into stages, taking the slowest encoder and channel", () => {
    const response = {
      timings_ms: { encode_dense: 40, encode_sparse: 5, exact_sql: 12, fusion: 0.03, hydrate: 9, verify: 3, revision_check: 2, total: 120 },
      channels: [
        { name: "dense", latency_ms: 30 },
        { name: "sparse", latency_ms: 55 },
      ],
    } as unknown as SearchResponse;
    const stages = traceStages(response);
    expect(stages.map((s) => s.key)).toEqual(["encode", "exact", "vector", "fusion", "verify"]);
    expect(stages.find((s) => s.key === "encode")?.ms).toBe(40);
    expect(stages.find((s) => s.key === "vector")?.ms).toBe(55);
    expect(stages.find((s) => s.key === "verify")?.ms).toBe(14);
  });

  it("drops stages that did not run", () => {
    const response = { timings_ms: { encode_dense: 10, fusion: 0.01 }, channels: [] } as unknown as SearchResponse;
    expect(traceStages(response).map((s) => s.key)).toEqual(["encode", "fusion"]);
  });
});

describe("animation helpers", () => {
  it("clamps bar fractions", () => {
    expect(clampFraction(-1)).toBe(0);
    expect(clampFraction(0.4)).toBe(0.4);
    expect(clampFraction(7)).toBe(1);
    expect(clampFraction(Number.NaN)).toBe(0);
  });

  it("eases counters out and stays within range", () => {
    expect(easeOutCubic(0)).toBe(0);
    expect(easeOutCubic(1)).toBe(1);
    expect(easeOutCubic(2)).toBe(1);
    expect(easeOutCubic(0.5)).toBeGreaterThan(0.5);
  });
});
