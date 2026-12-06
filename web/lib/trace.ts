import type { SearchMode, SearchResponse } from "./types";

export function expectedChannels(mode: SearchMode, hasImage: boolean, hasIdentifier: boolean): string[] {
  const channels: string[] = [];
  if (hasIdentifier) channels.push("exact");
  if (mode === "photo" && hasImage) channels.push("vision");
  channels.push("dense", "sparse");
  return channels;
}

export type Stage = { key: string; label: string; ms: number };

export function traceStages(response: SearchResponse): Stage[] {
  const t = response.timings_ms;
  const encode = Math.max(t.encode_dense ?? 0, t.encode_sparse ?? 0, t.encode_vision ?? 0, t.encode_clip_text ?? 0);
  const vector = Math.max(0, ...response.channels.map((c) => c.latency_ms));
  const stages: Stage[] = [
    { key: "encode", label: "Encode query", ms: encode },
    { key: "exact", label: "Exact SQL lookup", ms: t.exact_sql ?? 0 },
    { key: "vector", label: "Vector search", ms: vector },
    { key: "fusion", label: "Rank fusion", ms: t.fusion ?? 0 },
    { key: "verify", label: "Hydrate + verify", ms: (t.hydrate ?? 0) + (t.verify ?? 0) + (t.revision_check ?? 0) },
  ];
  return stages.filter((stage) => stage.ms > 0 || stage.key === "fusion");
}

export function clampFraction(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}
