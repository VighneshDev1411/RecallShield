"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, apiRequest, describeError } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import type { NotificationPage } from "@/lib/types";

function fetchNotifications(unreadOnly: boolean): Promise<NotificationPage> {
  return apiRequest<NotificationPage>(`/api/v1/notifications?limit=50${unreadOnly ? "&unread=true" : ""}`);
}

export function NotificationsInbox() {
  const [page, setPage] = useState<NotificationPage | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [unauthenticated, setUnauthenticated] = useState(false);

  const applyError = useCallback((caught: unknown) => {
    if (caught instanceof ApiError && caught.status === 401) setUnauthenticated(true);
    else setError(describeError(caught));
  }, []);

  const load = useCallback(async () => {
    try {
      setPage(await fetchNotifications(unreadOnly));
      setError(null);
    } catch (caught) {
      applyError(caught);
    }
  }, [applyError, unreadOnly]);

  useEffect(() => {
    let active = true;
    fetchNotifications(unreadOnly)
      .then((result) => {
        if (!active) return;
        setPage(result);
        setError(null);
      })
      .catch((caught) => active && applyError(caught));
    return () => {
      active = false;
    };
  }, [applyError, unreadOnly]);

  async function setRead(id: string, read: boolean) {
    try {
      await apiRequest(`/api/v1/notifications/${id}`, { method: "PATCH", json: { read } });
      await load();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  if (unauthenticated) {
    return (
      <div className="rounded-lg border border-ink-100 bg-white p-6">
        <p>Sign in to see alerts for your inventory.</p>
        <Link href="/login?next=/notifications" className="mt-3 inline-block rounded-md bg-ink-900 px-4 py-2 text-white">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-600">{page ? `${page.unread_count} unread` : ""} · In-app only; no emails or texts are sent.</p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
          Unread only
        </label>
      </div>
      {error ? <p role="alert" className="text-sm text-warn-800">{error}</p> : null}
      {!page ? (
        <p role="status">Loading alerts…</p>
      ) : page.items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-ink-200 p-8 text-center text-sm text-ink-600">
          No alerts. This only means no indexed notice listed an identifier from your opted-in items; it is not a safety determination.
        </div>
      ) : (
        <ul className="space-y-4">
          {page.items.map((note) => (
            <li key={note.id} className={`rounded-lg border bg-white p-4 ${note.read ? "border-ink-100" : "border-warn-600"}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  {note.read ? null : <span className="rounded bg-warn-600 px-1.5 py-0.5 text-xs text-white">New</span>}
                  <StatusBadge status={note.status} compact />
                  {note.superseded ? <span className="text-xs text-ink-500">superseded by a newer revision</span> : null}
                </div>
                <span className="text-xs text-ink-500">{formatDateTime(note.created_at)}</span>
              </div>
              <h2 className="mt-2 font-semibold">
                {note.item_name}
                {note.item_is_synthetic ? <span className="ml-2 rounded bg-ink-100 px-1.5 py-0.5 text-xs font-normal">synthetic</span> : null}
              </h2>
              <p className="text-sm">
                may be covered by <Link href={`/recalls/${note.recall_id}`} className="underline">{note.recall_title}</Link>
              </p>
              <p className="text-xs text-ink-500">Recall {note.recall_number ?? ""} · {formatDate(note.recall_date)} · product: {note.product_name}</p>
              <details className="mt-2 text-sm">
                <summary className="cursor-pointer">Evidence</summary>
                <EvidenceTable evidence={note.evidence} />
              </details>
              <div className="mt-3 flex flex-wrap gap-2 text-sm">
                {note.source_url ? (
                  <a href={note.source_url} target="_blank" rel="noreferrer" className="rounded-md bg-ink-900 px-3 py-1.5 text-white">Official action steps</a>
                ) : null}
                <button type="button" onClick={() => setRead(note.id, !note.read)} className="rounded-md border border-ink-200 px-3 py-1.5">
                  Mark as {note.read ? "unread" : "read"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
