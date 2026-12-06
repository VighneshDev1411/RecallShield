import { Platform, useWindowDimensions } from "react-native";

export const WIDE_BREAKPOINT = 1024;
export const NAV_WIDTH = 248;
export const CONTENT_MAX = 1200;
export const PAGE_PADDING = 40;

export type Layout = {
  isWeb: boolean;
  isWide: boolean;
  width: number;
  contentWidth: number;
};

export function layoutFor(width: number, platform: string): Layout {
  const isWeb = platform === "web";
  const isWide = isWeb && width >= WIDE_BREAKPOINT;
  const available = isWide ? width - NAV_WIDTH - 2 * PAGE_PADDING : width;
  return { isWeb, isWide, width, contentWidth: Math.max(0, Math.min(CONTENT_MAX, available)) };
}

export function gridColumns(containerWidth: number, minItemWidth: number, maxColumns: number): number {
  if (containerWidth <= 0 || minItemWidth <= 0) return 1;
  return Math.max(1, Math.min(maxColumns, Math.floor(containerWidth / minItemWidth)));
}

export function itemWidth(containerWidth: number, columns: number, gap: number): number {
  if (columns <= 1) return containerWidth;
  return Math.floor((containerWidth - gap * (columns - 1)) / columns);
}

export function useLayout(): Layout {
  const { width } = useWindowDimensions();
  return layoutFor(width, Platform.OS);
}

export const WIDE_PAGE = {
  width: "100%",
  maxWidth: CONTENT_MAX + 2 * PAGE_PADDING,
  alignSelf: "center",
  paddingHorizontal: PAGE_PADDING,
  paddingTop: 36,
  paddingBottom: 64,
} as const;
