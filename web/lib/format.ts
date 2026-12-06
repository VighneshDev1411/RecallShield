import type { IconName } from "@/components/Icon";
import type { StatusTones } from "./theme";
import type { MatchStatus } from "./types";

export type StatusCopy = {
  label: string;
  short: string;
  detail: string;
  symbol: IconName;
  tone: keyof StatusTones;
};

export const STATUS_COPY: Record<MatchStatus, StatusCopy> = {
  CRITERIA_MATCHED: {
    label: "Criteria matched — verify the official notice",
    short: "Criteria matched",
    detail: "Every reviewed criterion in one applicability group matched what you confirmed.",
    symbol: "warning",
    tone: "matched",
  },
  NEEDS_VERIFICATION: {
    label: "Potential match — verify against the official notice",
    short: "Potential match",
    detail: "Plausible candidate, but some criteria are missing, ambiguous or need the manufacturer's check.",
    symbol: "help-circle",
    tone: "verify",
  },
  IDENTIFIER_CONFLICT: {
    label: "Identifier conflict",
    short: "Identifier conflict",
    detail: "Your confirmed details contradict every reviewed criterion for this notice. This is not a safety guarantee.",
    symbol: "remove-circle",
    tone: "conflict",
  },
  INSUFFICIENT_EVIDENCE: {
    label: "Weak evidence — not an alert",
    short: "Weak evidence",
    detail: "Retrieved by similarity only; the source and identity evidence are too weak to suggest a match.",
    symbol: "ellipse-outline",
    tone: "weak",
  },
};

export function statusCopy(status: string): StatusCopy {
  return STATUS_COPY[status as MatchStatus] ?? STATUS_COPY.INSUFFICIENT_EVIDENCE;
}

export const OUTCOME_COPY: Record<string, { label: string; symbol: IconName; tone: keyof StatusTones }> = {
  TRUE: { label: "Met", symbol: "checkmark-circle", tone: "matched" },
  FALSE: { label: "Not met", symbol: "close-circle", tone: "conflict" },
  UNKNOWN: { label: "Unknown", symbol: "help-circle-outline", tone: "verify" },
};

export function outcomeCopy(outcome: string) {
  return OUTCOME_COPY[outcome] ?? OUTCOME_COPY.UNKNOWN!;
}

function parseDate(value: string): Date {
  return new Date(value.length === 10 ? `${value}T00:00:00Z` : value);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "Unknown date";
  const date = parseDate(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

export function formatMonthYear(value: string | null | undefined): string {
  if (!value) return "?";
  const date = parseDate(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", { year: "numeric", month: "short", timeZone: "UTC" });
}

export function formatRelative(value: string | null | undefined, now: Date = new Date()): string {
  if (!value) return "never";
  const date = parseDate(value);
  if (Number.isNaN(date.getTime())) return value;
  const seconds = Math.round((now.getTime() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} d ago`;
  return formatDate(value);
}

export function formatAge(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "unknown age";
  if (hours < 1) return "under an hour old";
  if (hours < 48) return `${Math.round(hours)} hours old`;
  return `${Math.round(hours / 24)} days old`;
}

export function formatCount(value: number): string {
  return value.toLocaleString("en-US");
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
  const labels: Record<string, string> = {
    dense: "Semantic",
    sparse: "Keywords",
    vision: "Image",
    exact: "Exact identifier",
  };
  return labels[channel] ?? channel;
}

export function channelIcon(channel: string): IconName {
  const icons: Record<string, IconName> = {
    dense: "sparkles",
    sparse: "text",
    vision: "image-outline",
    exact: "finger-print-outline",
  };
  return icons[channel] ?? "ellipse";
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

export function toIsoDate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function greeting(now: Date = new Date()): string {
  const hour = now.getHours();
  if (hour < 5) return "Good evening";
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function initials(email: string | null | undefined): string {
  if (!email) return "?";
  const name = email.split("@")[0] ?? "";
  const parts = name.split(/[._-]+/).filter(Boolean);
  const letters = parts.length > 1 ? `${parts[0]![0]}${parts[1]![0]}` : name.slice(0, 2);
  return letters.toUpperCase() || "?";
}

export function isRecent(recallDate: string | null | undefined, now: number, days = 14): boolean {
  if (!recallDate) return false;
  const time = new Date(`${recallDate}T00:00:00Z`).getTime();
  return !Number.isNaN(time) && now - time < days * 86400000;
}

export function secondsAgo(since: Date | null, now: number): string {
  if (!since) return "connecting…";
  const seconds = Math.max(0, Math.round((now - since.getTime()) / 1000));
  return seconds < 2 ? "just now" : `${seconds}s ago`;
}
