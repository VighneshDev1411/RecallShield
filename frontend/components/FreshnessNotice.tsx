import { formatDate, formatDateTime } from "@/lib/format";
import { serverGet } from "@/lib/server";
import type { SystemStatus } from "@/lib/types";

export async function FreshnessNotice() {
  const { data } = await serverGet<SystemStatus>("/api/v1/system/status");
  if (!data) {
    return (
      <p role="status" className="rounded-md border border-amber-500 bg-amber-50 p-3 text-sm text-amber-900">
        Data freshness is unavailable because the API is not reachable. Search results may be unavailable.
      </p>
    );
  }
  const stale = data.freshness.stale;
  return (
    <section aria-label="Data coverage" className="grid gap-3 rounded-lg border border-ink-100 bg-white p-4 text-sm sm:grid-cols-4">
      <div>
        <p className="text-xs uppercase text-ink-500">Official notices indexed</p>
        <p className="text-lg font-semibold">{data.corpus.recalls.toLocaleString()}</p>
      </div>
      <div>
        <p className="text-xs uppercase text-ink-500">Recall dates covered</p>
        <p>{formatDate(data.corpus.recall_date_min)} – {formatDate(data.corpus.recall_date_max)}</p>
      </div>
      <div>
        <p className="text-xs uppercase text-ink-500">Last synced</p>
        <p>
          {formatDateTime(data.snapshot.last_ingested_at)}
          {stale ? <span className="ml-1 rounded bg-amber-100 px-1 text-xs text-amber-900">stale snapshot</span> : null}
        </p>
      </div>
      <div>
        <p className="text-xs uppercase text-ink-500">Notices with reviewed rules</p>
        <p>{data.corpus.products_with_reviewed_rules} (others need official verification)</p>
      </div>
      <p className="text-xs text-ink-500 sm:col-span-4">
        Source: {data.source}. Snapshot {data.snapshot.snapshot_id ?? "unknown"}. Coverage is limited to the indexed date range.
      </p>
    </section>
  );
}
