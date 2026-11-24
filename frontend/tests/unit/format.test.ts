import { describe, expect, it } from "vitest";
import { fieldLabel, formatMetric, groupByRecall, statusCopy } from "@/lib/format";

describe("status copy", () => {
  it("never claims an item is safe or recalled", () => {
    const labels = ["CRITERIA_MATCHED", "NEEDS_VERIFICATION", "IDENTIFIER_CONFLICT", "INSUFFICIENT_EVIDENCE"].map((s) => statusCopy(s).label.toLowerCase());
    for (const label of labels) {
      expect(label).not.toContain("safe");
      expect(label).not.toContain("not recalled");
    }
    expect(statusCopy("NEEDS_VERIFICATION").label).toBe("Potential match — verify against official notice");
    expect(statusCopy("CRITERIA_MATCHED").label).toBe("Criteria matched — verify official notice");
  });

  it("falls back to weak evidence for unknown statuses", () => {
    expect(statusCopy("SOMETHING_ELSE").label).toContain("Weak evidence");
  });

  it("pairs every status with a non-colour icon", () => {
    for (const status of ["CRITERIA_MATCHED", "NEEDS_VERIFICATION", "IDENTIFIER_CONFLICT", "INSUFFICIENT_EVIDENCE"]) {
      expect(statusCopy(status).icon.length).toBeGreaterThan(0);
    }
  });
});

describe("formatting helpers", () => {
  it("groups product results by recall notice preserving order", () => {
    const groups = groupByRecall([
      { recall_id: "a", product_id: "1" },
      { recall_id: "b", product_id: "2" },
      { recall_id: "a", product_id: "3" },
    ]);
    expect(groups.map((g) => [g.recallId, g.items.length])).toEqual([["a", 2], ["b", 1]]);
  });

  it("renders missing metrics as a dash instead of zero", () => {
    expect(formatMetric(null)).toBe("—");
    expect(formatMetric(0)).toBe("0.000");
  });

  it("labels verification fields for people", () => {
    expect(fieldLabel("serial_verification")).toBe("Manufacturer serial check");
    expect(fieldLabel("custom_thing")).toBe("custom thing");
  });
});
