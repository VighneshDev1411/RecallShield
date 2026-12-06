import { describe, expect, it } from "@jest/globals";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { AUTO_SIGN_IN, demoAccountFrom } from "@/lib/config";
import { joinMessage } from "@/lib/dialog";
import { CONTENT_MAX, NAV_WIDTH, PAGE_PADDING, WIDE_BREAKPOINT, gridColumns, itemWidth, layoutFor } from "@/lib/layout";

const ROOT = process.cwd();

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name: string) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

function usedIconNames(): Set<string> {
  const names = new Set<string>();
  const pattern = /(?:name|icon|symbol|activeIcon)[=:]\s*\{?\s*(?:[^"{}\n]*\?\s*)?"([a-z][a-z0-9-]+)"/g;
  for (const file of [...sourceFiles(join(ROOT, "app")), ...sourceFiles(join(ROOT, "components")), ...sourceFiles(join(ROOT, "lib"))]) {
    const text = readFileSync(file, "utf8");
    if (!text.includes("Icon")) continue;
    for (const match of text.matchAll(pattern)) names.add(match[1] ?? "");
  }
  return names;
}

describe("icons", () => {
  const glyphs = JSON.parse(
    readFileSync(join(ROOT, "node_modules/@expo/vector-icons/build/vendor/react-native-vector-icons/glyphmaps/Ionicons.json"), "utf8"),
  ) as Record<string, number>;

  it("only uses icon names that exist in the web icon set", () => {
    const used = [...usedIconNames()];
    expect(used.length).toBeGreaterThan(20);
    expect(used.filter((name) => !(name in glyphs))).toEqual([]);
  });
});

describe("layout", () => {
  it("switches to the desktop layout at the breakpoint", () => {
    expect(layoutFor(WIDE_BREAKPOINT).isWide).toBe(true);
    expect(layoutFor(WIDE_BREAKPOINT - 1).isWide).toBe(false);
  });

  it("subtracts the sidebar and padding and caps the content width", () => {
    expect(layoutFor(1200).contentWidth).toBe(1200 - NAV_WIDTH - 2 * PAGE_PADDING);
    expect(layoutFor(3000).contentWidth).toBe(CONTENT_MAX);
    expect(layoutFor(390).contentWidth).toBe(390);
  });

  it("computes grid columns and item widths", () => {
    expect(gridColumns(1112, 250, 4)).toBe(4);
    expect(gridColumns(600, 250, 4)).toBe(2);
    expect(gridColumns(0, 250, 4)).toBe(1);
    expect(itemWidth(1112, 4, 20)).toBe(263);
    expect(itemWidth(500, 1, 20)).toBe(500);
  });
});

describe("dialogs", () => {
  it("joins a title and message for browser dialogs", () => {
    expect(joinMessage("Delete this item?", "Its photo is removed too.")).toBe("Delete this item?\n\nIts photo is removed too.");
    expect(joinMessage("Saved")).toBe("Saved");
  });
});

describe("demo auto sign-in", () => {
  it("is on only when both the demo email and password are set", () => {
    expect(demoAccountFrom(" demo@example.test ", "secret")).toEqual({ email: "demo@example.test", password: "secret" });
    expect(demoAccountFrom("demo@example.test", "")).toBeNull();
    expect(demoAccountFrom("", "secret")).toBeNull();
    expect(demoAccountFrom(undefined, undefined)).toBeNull();
  });

  it("is off in normal builds", () => {
    expect(AUTO_SIGN_IN).toBe(false);
  });
});
