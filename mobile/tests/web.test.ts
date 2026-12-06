import { describe, expect, it } from "@jest/globals";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { joinMessage } from "@/lib/dialog";
import { CONTENT_MAX, NAV_WIDTH, PAGE_PADDING, WIDE_BREAKPOINT, gridColumns, itemWidth, layoutFor } from "@/lib/layout";
import { WEB_ICONS, WEB_ICON_FALLBACK, webIconName } from "@/lib/webIcons";

const ROOT = process.cwd();

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name: string) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

function usedSymbolNames(): Set<string> {
  const names = new Set<string>();
  const pattern = /(?:name|icon|symbol|activeIcon)[=:]\s*\{?\s*"([a-z][a-z0-9.]+)"/g;
  for (const file of [...sourceFiles(join(ROOT, "app")), ...sourceFiles(join(ROOT, "components"))]) {
    const text = readFileSync(file, "utf8");
    for (const match of text.matchAll(pattern)) {
      const name = match[1] ?? "";
      if (name.includes(".") || name in WEB_ICONS) names.add(name);
    }
  }
  return names;
}

describe("web icons", () => {
  const glyphs = JSON.parse(
    readFileSync(join(ROOT, "node_modules/@expo/vector-icons/build/vendor/react-native-vector-icons/glyphmaps/Ionicons.json"), "utf8"),
  ) as Record<string, number>;

  it("maps every SF Symbol to a real Ionicons glyph", () => {
    for (const [sf, ion] of Object.entries(WEB_ICONS)) {
      expect({ sf, ok: ion in glyphs }).toEqual({ sf, ok: true });
    }
    expect(WEB_ICON_FALLBACK in glyphs).toBe(true);
  });

  it("has a web icon for every dotted SF Symbol the app uses", () => {
    const missing = [...usedSymbolNames()].filter((name) => !(name in WEB_ICONS));
    expect(missing).toEqual([]);
  });

  it("falls back for unknown names", () => {
    expect(webIconName("magnifyingglass")).toBe("search");
    expect(webIconName("no.such.symbol")).toBe(WEB_ICON_FALLBACK);
  });
});

describe("layout", () => {
  it("is wide only on web at or above the breakpoint", () => {
    expect(layoutFor(WIDE_BREAKPOINT, "web").isWide).toBe(true);
    expect(layoutFor(WIDE_BREAKPOINT - 1, "web").isWide).toBe(false);
    expect(layoutFor(1600, "ios").isWide).toBe(false);
  });

  it("subtracts the sidebar and padding and caps the content width", () => {
    expect(layoutFor(1200, "web").contentWidth).toBe(1200 - NAV_WIDTH - 2 * PAGE_PADDING);
    expect(layoutFor(3000, "web").contentWidth).toBe(CONTENT_MAX);
    expect(layoutFor(390, "web").contentWidth).toBe(390);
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
