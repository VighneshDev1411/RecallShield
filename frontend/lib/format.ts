import type { MatchStatus } from "./types";

export const STATUS_COPY: Record<MatchStatus, { label: string; detail: string; icon: string; tone: string }> = {
  CRITERIA_MATCHED: {
    label: "Criteria matched — verify official notice",
    detail: "Every reviewed criterion in one applicability group matched what you confirmed.",
    icon: "!",
    tone: "border-warn-600 bg-warn-50 text-warn-800",
  },
  NEEDS_VERIFICATION: {
    label: "Potential match — verify against official notice",
    detail: "Plausible candidate, but some criteria are missing, ambiguous or need the manufacturer's check.",
    icon: "?",
    tone: "border-amber-500 bg-amber-50 text-amber-900",
  },
  IDENTIFIER_CONFLICT: {
    label: "Identifier conflict",
    detail: "Your confirmed details contradict every reviewed criterion for this notice. This is not a safety guarantee.",
    icon: "≠",
    tone: "border-ink-400 bg-ink-50 text-ink-700",
  },
  INSUFFICIENT_EVIDENCE: {
    label: "Weak evidence — not an alert",
    detail: "Retrieved by similarity only; the source and identity evidence are too weak to suggest a match.",
    icon: "·",
    tone: "border-ink-200 bg-white text-ink-600",
  },
};

export function statusCopy(status: string) {
  return STATUS_COPY[status as MatchStatus] ?? STATUS_COPY.INSUFFICIENT_EVIDENCE;
}

export const OUTCOME_COPY: Record<string, { label: string; icon: string; tone: string }> = {
  TRUE: { label: "Met", icon: "✓", tone: "text-warn-800" },
  FALSE: { label: "Not met", icon: "✕", tone: "text-ink-700" },
  UNKNOWN: { label: "Unknown", icon: "?", tone: "text-amber-800" },
};

export function formatDate(value: string | null | undefined): string {
  if (!value) return "Unknown date";
  const date = new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "never";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
}

export function formatMetric(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export function formatMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return value >= 100 ? `${Math.round(value)} ms` : `${value.toFixed(1)} ms`;
}

export function fieldLabel(field: string): string {
  const labels: Record<string, string> = {
    model: "Model",
    brand: "Brand",
    upc: "UPC / GTIN",
    serial: "Serial number",
    purchase_date: "Purchase date",
    manufacture_date: "Manufacture date",
    region: "Region",
    serial_verification: "Manufacturer serial check",
    date_code_verification: "Date code check",
    physical_feature_verification: "Physical feature check",
    external_verification: "External verification",
    rule_coverage: "Rule coverage",
  };
  return labels[field] ?? field.replaceAll("_", " ");
}

export function channelLabel(channel: string): string {
  return { dense: "Semantic (BGE)", sparse: "Lexical (BM25)", vision: "Image (CLIP)", exact: "Exact identifier" }[channel] ?? channel;
}

export function groupByRecall<T extends { recall_id: string }>(items: T[]): { recallId: string; items: T[] }[] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const list = groups.get(item.recall_id) ?? [];
    list.push(item);
    groups.set(item.recall_id, list);
  }
  return [...groups.entries()].map(([recallId, list]) => ({ recallId, items: list }));
}
