import { describe, expect, it } from "@jest/globals";
import { absoluteUrl, DEFAULT_API_URL, normalizeBaseUrl } from "@/lib/config";
import {
  fieldLabel,
  formatAge,
  formatDate,
  formatMonthYear,
  formatRelative,
  groupByRecall,
  initials,
  statusCopy,
  toIsoDate,
} from "@/lib/format";

describe("status copy", () => {
  it("never labels weak evidence as an alert", () => {
    expect(statusCopy("INSUFFICIENT_EVIDENCE").short).toBe("Weak evidence");
    expect(statusCopy("INSUFFICIENT_EVIDENCE").tone).toBe("weak");
  });

  it("falls back to weak evidence for unknown statuses", () => {
    expect(statusCopy("SOMETHING_NEW").tone).toBe("weak");
  });

  it("keeps the verify-the-notice wording for matches", () => {
    expect(statusCopy("CRITERIA_MATCHED").label).toContain("verify the official notice");
  });
});

describe("dates", () => {
  it("formats date-only strings in UTC", () => {
    expect(formatDate("2024-10-17")).toBe("Oct 17, 2024");
    expect(formatMonthYear("2026-11-24")).toBe("Nov 2026");
    expect(formatDate(null)).toBe("Unknown date");
  });

  it("describes relative times", () => {
    const now = new Date("2026-11-25T12:00:00Z");
    expect(formatRelative("2026-11-25T11:59:30Z", now)).toBe("just now");
    expect(formatRelative("2026-11-25T11:20:00Z", now)).toBe("40 min ago");
    expect(formatRelative("2026-11-24T12:00:00Z", now)).toBe("1 d ago");
    expect(formatRelative(null, now)).toBe("never");
  });

  it("formats snapshot age", () => {
    expect(formatAge(0.2)).toBe("under an hour old");
    expect(formatAge(30)).toBe("30 hours old");
    expect(formatAge(96)).toBe("4 days old");
    expect(formatAge(null)).toBe("unknown age");
  });

  it("produces ISO dates from local calendar dates", () => {
    expect(toIsoDate(new Date(2025, 0, 9))).toBe("2025-01-09");
  });
});

describe("labels", () => {
  it("maps known fields and humanizes the rest", () => {
    expect(fieldLabel("upc")).toBe("UPC / GTIN");
    expect(fieldLabel("lot_code")).toBe("lot code");
  });

  it("builds initials from an email", () => {
    expect(initials("jane.doe@example.com")).toBe("JD");
    expect(initials("demo@recallshield.local")).toBe("DE");
    expect(initials(null)).toBe("?");
  });

  it("groups results by recall while keeping order", () => {
    const groups = groupByRecall([
      { recall_id: "a", n: 1 },
      { recall_id: "b", n: 2 },
      { recall_id: "a", n: 3 },
    ]);
    expect(groups.map((g) => g.recallId)).toEqual(["a", "b"]);
    expect(groups[0]!.items.map((i) => i.n)).toEqual([1, 3]);
  });
});

describe("server address", () => {
  it("normalizes user-entered addresses", () => {
    expect(normalizeBaseUrl("192.168.1.20:8000/")).toBe("http://192.168.1.20:8000");
    expect(normalizeBaseUrl("https://api.example.test///")).toBe("https://api.example.test");
    expect(normalizeBaseUrl("  ")).toBe(DEFAULT_API_URL);
  });

  it("resolves relative image paths against the server", () => {
    expect(absoluteUrl("http://10.0.0.2:8000", "/api/v1/images/x")).toBe("http://10.0.0.2:8000/api/v1/images/x");
    expect(absoluteUrl("http://10.0.0.2:8000", "https://cdn.test/a.jpg")).toBe("https://cdn.test/a.jpg");
    expect(absoluteUrl("http://10.0.0.2:8000", null)).toBeNull();
  });
});
