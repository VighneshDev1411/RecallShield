"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Dialog } from "@/components/Dialog";
import { EvidenceTable } from "@/components/EvidenceTable";
import { ItemForm } from "@/components/ItemForm";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, apiRequest, describeError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { InventoryInput, InventoryItem, InventoryPage, MatchPage } from "@/lib/types";

const INDEX_LABEL: Record<string, string> = {
  pending: "Indexing…",
  indexed: "Matching active",
  not_opted_in: "Alerts off",
  deleted: "Deleted",
};

function fetchInventory(after: string | null): Promise<InventoryPage> {
  return apiRequest<InventoryPage>(`/api/v1/inventory?limit=20${after ? `&cursor=${encodeURIComponent(after)}` : ""}`);
}

function MatchHistory({ item }: { item: InventoryItem }) {
  const [page, setPage] = useState<MatchPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    apiRequest<MatchPage>(`/api/v1/inventory/${item.id}/matches?limit=20`)
      .then(setPage)
      .catch((caught) => setError(describeError(caught)));
  }, [item.id, item.revision]);
  if (error) return <p role="alert" className="text-sm text-warn-800">{error}</p>;
  if (!page) return <p role="status" className="text-sm text-ink-600">Loading match history…</p>;
  if (!page.items.length) return <p className="text-sm text-ink-600">No candidate notices recorded for this item yet.</p>;
  return (
    <ul className="space-y-3">
      {page.items.map((match) => (
        <li key={match.id} className={`rounded-md border p-3 ${match.superseded ? "border-ink-100 opacity-70" : "border-ink-200"}`}>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={match.status} compact />
            <span className="text-xs text-ink-600">
              {match.candidate_strength === "strict_exact" ? "exact identifier" : `${match.candidate_strength.replaceAll("_", " ")} candidate (no alert)`} ·{" "}
              {match.direction === "reverse" ? "found when notice was ingested" : "found when item was saved"}
              {match.superseded ? " · superseded" : ""}
            </span>
          </div>
          <p className="mt-1 text-sm font-medium">
            <Link href={`/recalls/${match.recall_id}`} className="underline">{match.recall_title}</Link>
          </p>
          <p className="text-xs text-ink-500">Recall {formatDate(match.recall_date)} · notice revision {match.recall_revision} · item revision {match.item_revision}</p>
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer">Evidence</summary>
            <EvidenceTable evidence={match.evidence} />
          </details>
        </li>
      ))}
    </ul>
  );
}

export function InventoryManager() {
  const [items, setItems] = useState<InventoryItem[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unauthenticated, setUnauthenticated] = useState(false);
  const [editing, setEditing] = useState<InventoryItem | "new" | null>(null);
  const [deleting, setDeleting] = useState<InventoryItem | null>(null);
  const [historyFor, setHistoryFor] = useState<InventoryItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const applyPage = useCallback((page: InventoryPage, append: boolean) => {
    setItems((current) => (append && current ? [...current, ...page.items] : page.items));
    setCursor(page.next_cursor ?? null);
    setError(null);
  }, []);

  const applyError = useCallback((caught: unknown) => {
    if (caught instanceof ApiError && caught.status === 401) setUnauthenticated(true);
    else setError(describeError(caught));
  }, []);

  const load = useCallback(
    async (after: string | null = null) => {
      try {
        applyPage(await fetchInventory(after), Boolean(after));
      } catch (caught) {
        applyError(caught);
      }
    },
    [applyError, applyPage],
  );

  useEffect(() => {
    let active = true;
    fetchInventory(null)
      .then((page) => active && applyPage(page, false))
      .catch((caught) => active && applyError(caught));
    return () => {
      active = false;
    };
  }, [applyError, applyPage]);

  useEffect(() => {
    if (!items?.some((item) => item.index_status === "pending")) return;
    const timer = setTimeout(() => void load(), 3000);
    return () => clearTimeout(timer);
  }, [items, load]);

  async function save(input: InventoryInput, image: File | null, serialTouched: boolean) {
    setBusy(true);
    setFormError(null);
    try {
      const form = new FormData();
      if (editing === "new") {
        form.set("item", JSON.stringify(input));
        if (image) form.set("image", image);
        await apiRequest("/api/v1/inventory", { method: "POST", form });
      } else if (editing) {
        const { serial, ...rest } = input;
        const patch: Record<string, unknown> = { ...rest, expected_revision: editing.revision };
        if (serialTouched) patch.serial = serial;
        form.set("item", JSON.stringify(patch));
        if (image) form.set("image", image);
        await apiRequest(`/api/v1/inventory/${editing.id}`, { method: "PATCH", form });
      }
      setEditing(null);
      await load();
    } catch (caught) {
      setFormError(caught instanceof ApiError && caught.status === 409 ? "This item changed elsewhere. Close and reopen it to edit the latest version." : describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function toggleOptIn(item: InventoryItem) {
    try {
      await apiRequest(`/api/v1/inventory/${item.id}`, { method: "PATCH", json: { opt_in: !item.opt_in, expected_revision: item.revision } });
      await load();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    setBusy(true);
    try {
      await apiRequest(`/api/v1/inventory/${deleting.id}`, { method: "DELETE" });
      setDeleting(null);
      await load();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  if (unauthenticated) {
    return (
      <div className="rounded-lg border border-ink-100 bg-white p-6">
        <p>Sign in with a local demo account to manage an inventory.</p>
        <Link href="/login?next=/inventory" className="mt-3 inline-block rounded-md bg-ink-900 px-4 py-2 text-white">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink-600">Items marked synthetic are fabricated demo data. Serial numbers are stored privately and never shown in full.</p>
        <button type="button" onClick={() => { setFormError(null); setEditing("new"); }} className="rounded-md bg-ink-900 px-4 py-2 font-medium text-white hover:bg-ink-800">
          Add item
        </button>
      </div>
      {error ? <p role="alert" className="rounded-md border border-warn-600 bg-warn-50 p-3 text-sm text-warn-800">{error}</p> : null}
      {items === null ? (
        <p role="status">Loading inventory…</p>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-dashed border-ink-200 p-8 text-center text-sm text-ink-600">
          No items yet. Add something you own to check it against current and future notices.
        </div>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2">
          {items.map((item) => (
            <li key={item.id} className="space-y-3 rounded-lg border border-ink-100 bg-white p-4">
              <div className="flex gap-3">
                {item.image_url ? (
                  <img src={item.image_url} alt={`Photo of ${item.name}`} className="h-16 w-16 rounded-md border border-ink-100 object-cover" />
                ) : null}
                <div className="min-w-0 flex-1">
                  <h2 className="font-semibold">
                    {item.name}
                    {item.is_synthetic ? <span className="ml-2 rounded bg-ink-100 px-1.5 py-0.5 text-xs font-normal text-ink-700">synthetic</span> : null}
                  </h2>
                  <p className="text-sm text-ink-600">
                    {[item.brand, item.model && `model ${item.model}`, item.upc && `UPC ${item.upc}${item.upc_valid === false ? " (invalid check digit)" : ""}`].filter(Boolean).join(" · ") || "No identifiers"}
                  </p>
                  <p className="text-xs text-ink-500">
                    {item.purchase_date ? `Bought ${formatDate(item.purchase_date)} · ` : ""}
                    {item.has_serial ? `Serial ${item.serial_masked} · ` : ""}revision {item.revision}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="rounded border border-ink-200 px-2 py-0.5 text-xs" role="status">
                  {INDEX_LABEL[item.index_status] ?? item.index_status}
                </span>
                <span className="text-xs text-ink-600">{item.active_matches} current candidate notice(s)</span>
              </div>
              <div className="flex flex-wrap gap-2 text-sm">
                <button type="button" role="switch" aria-checked={item.opt_in} onClick={() => toggleOptIn(item)} className="rounded-md border border-ink-200 px-3 py-1 hover:bg-ink-50">
                  Alerts: {item.opt_in ? "on" : "off"}
                </button>
                <button type="button" onClick={() => setHistoryFor(item)} className="rounded-md border border-ink-200 px-3 py-1 hover:bg-ink-50">
                  Match history
                </button>
                <button type="button" onClick={() => { setFormError(null); setEditing(item); }} className="rounded-md border border-ink-200 px-3 py-1 hover:bg-ink-50">
                  Edit
                </button>
                <button type="button" onClick={() => setDeleting(item)} className="rounded-md border border-ink-200 px-3 py-1 text-warn-800 hover:bg-warn-50">
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {cursor ? (
        <button type="button" onClick={() => void load(cursor)} className="rounded-md border border-ink-200 px-4 py-2">
          Load more
        </button>
      ) : null}
      <Dialog open={editing !== null} title={editing === "new" ? "Add inventory item" : "Edit item"} onClose={() => setEditing(null)}>
        {editing !== null ? (
          <ItemForm key={editing === "new" ? "new" : `${editing.id}-${editing.revision}`} item={editing === "new" ? null : editing} busy={busy} error={formError} onSubmit={save} onCancel={() => setEditing(null)} />
        ) : null}
      </Dialog>
      <Dialog open={deleting !== null} title="Delete item?" onClose={() => setDeleting(null)}>
        <p className="text-sm">
          “{deleting?.name}” and its private match history and photo will be removed. Future recalls will not alert you about it.
        </p>
        <div className="mt-4 flex justify-end gap-3">
          <button type="button" onClick={() => setDeleting(null)} className="rounded-md border border-ink-200 px-4 py-2">Keep item</button>
          <button type="button" onClick={confirmDelete} disabled={busy} className="rounded-md bg-warn-700 px-4 py-2 font-medium text-white disabled:opacity-60">
            Delete
          </button>
        </div>
      </Dialog>
      <Dialog open={historyFor !== null} title={`Match history: ${historyFor?.name ?? ""}`} onClose={() => setHistoryFor(null)}>
        {historyFor ? <MatchHistory item={historyFor} /> : null}
      </Dialog>
    </div>
  );
}
