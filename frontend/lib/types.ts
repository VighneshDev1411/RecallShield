import type { components } from "./api-schema";

type Schemas = components["schemas"];

export type SearchResponse = Schemas["SearchResponse"];
export type SearchResult = Schemas["SearchResult"];
export type ChannelReport = Schemas["ChannelReport"];
export type EvidenceItem = Schemas["EvidenceItem"];
export type RecallDetail = Schemas["RecallDetail"];
export type ProductOut = Schemas["ProductOut"];
export type InventoryItem = Schemas["InventoryItemOut"];
export type InventoryPage = Schemas["InventoryPage"];
export type MatchOut = Schemas["MatchOut"];
export type MatchPage = Schemas["MatchPage"];
export type NotificationItem = Schemas["NotificationOut"];
export type NotificationPage = Schemas["NotificationPage"];
export type Me = Schemas["MeResponse"];
export type OcrResponse = Schemas["OcrResponse"];
export type MatchStatus = "CRITERIA_MATCHED" | "NEEDS_VERIFICATION" | "IDENTIFIER_CONFLICT" | "INSUFFICIENT_EVIDENCE";

export type SearchMetadata = {
  query_text: string;
  confirmed_brand?: string | null;
  confirmed_model?: string | null;
  confirmed_upc?: string | null;
  confirmed_serial?: string | null;
  suggested_model?: string | null;
  purchase_date?: string | null;
  region?: string | null;
  category_filter?: string | null;
  date_from?: string | null;
  date_to?: string | null;
  top_k?: number;
  strategy?: string;
  receipt_line?: boolean;
};

export type InventoryInput = {
  name: string;
  description: string;
  brand: string | null;
  model: string | null;
  upc: string | null;
  serial: string | null;
  purchase_date: string | null;
  category: string | null;
  opt_in: boolean;
};

export type SystemStatus = {
  source: string;
  freshness: { age_hours: number | null; stale: boolean };
  snapshot: { snapshot_id: string | null; snapshot_hash: string | null; last_ingested_at: string | null; coverage: Record<string, unknown> | null };
  corpus: {
    recalls: number;
    active_products: number;
    products_pending_index: number;
    images_by_fetch_status: Record<string, number>;
    products_with_reviewed_rules: number;
    recall_date_min: string | null;
    recall_date_max: string | null;
  };
  jobs: { backlog: number; dead_letters: number };
  encoders: Record<string, { loaded: boolean; model: string | null }>;
  disclaimer: string;
};

export type MetricMap = Record<string, number | null>;

export type StrategyResult = {
  id: string;
  strategy: string;
  label: string;
  subset: string;
  n_eligible: number;
  n_unsupported: number;
  n_failed: number;
  metrics: MetricMap;
  ci?: Record<string, [number, number]>;
  latency_ms?: { p50: number; p95: number; p99: number; mean: number; n: number };
  qps?: number | null;
  failure_rate?: number;
};

export type RunSummary = {
  run_id: string;
  run_type: string;
  status: string;
  created_at: string;
  dataset_hash: string | null;
  corpus_fingerprint: string | null;
  protocol: string | null;
  split: string | null;
  label: string | null;
  headline: Record<string, unknown> | null;
};

export type RunDetail = {
  run_id: string;
  manifest: Record<string, unknown> & { run_type?: string; status?: string; created_at?: string };
  config: Record<string, unknown> | null;
  aggregate: (Record<string, unknown> & { strategies?: StrategyResult[] }) | null;
  plots: string[];
  has_report: boolean;
};
