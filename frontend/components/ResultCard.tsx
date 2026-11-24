"use client";

import Link from "next/link";
import { useState } from "react";
import { EvidenceTable } from "@/components/EvidenceTable";
import { StatusBadge } from "@/components/StatusBadge";
import { channelLabel, fieldLabel, formatDate } from "@/lib/format";
import type { SearchResult } from "@/lib/types";

function ProductImage({ result }: { result: SearchResult }) {
  if (!result.image_url) {
    return (
      <div className="grid h-28 w-28 shrink-0 place-items-center rounded-md border border-dashed border-ink-200 bg-paper text-center text-xs text-ink-500">
        No official image
      </div>
    );
  }
  return (
    <figure className="w-28 shrink-0">
      <img src={result.image_url} alt={`Official CPSC photo for ${result.title}`} className="h-28 w-28 rounded-md border border-ink-100 bg-white object-contain" loading="lazy" />
      {result.image_association === "notice_shared" ? (
        <figcaption className="mt-1 text-[11px] leading-tight text-ink-500">Notice photo, may show other variants</figcaption>
      ) : null}
    </figure>
  );
}

function WhyMatched({ result }: { result: SearchResult }) {
  const channels = Object.entries(result.channel_ranks);
  return (
    <div className="space-y-3 text-sm">
      <ul className="flex flex-wrap gap-2" aria-label="Channel ranks">
        {result.exact_match ? (
          <li className="rounded border border-ink-200 bg-ink-50 px-2 py-1">
            {channelLabel("exact")}: <strong>{result.exact_match === "strict" ? "strict match" : "separator-insensitive match only"}</strong>
          </li>
        ) : null}
        {channels.map(([channel, rank]) => (
          <li key={channel} className="rounded border border-ink-200 px-2 py-1">
            {channelLabel(channel)}: rank <strong>{rank}</strong>
          </li>
        ))}
        <li className="rounded border border-ink-200 px-2 py-1">RRF score {result.fusion_score.toFixed(5)}</li>
      </ul>
      {result.exact_evidence.length ? (
        <ul className="space-y-1">
          {result.exact_evidence.map((item, index) => (
            <li key={index} className="text-ink-700">
              <span className="font-mono">{item.raw_value}</span> ({item.kind}, {item.provenance.replaceAll("_", " ")}, {item.trust}): {item.evidence_text}
            </li>
          ))}
        </ul>
      ) : null}
      <EvidenceTable evidence={result.evidence} />
      <p className="text-xs text-ink-500">Ranks and fusion scores are retrieval evidence, not probabilities of a recall.</p>
    </div>
  );
}

export function ResultCard({ results, onRefine }: { results: SearchResult[]; onRefine?: (field: string) => void }) {
  const primary = results[0]!;
  const [open, setOpen] = useState(false);
  const missing = primary.missing_fields;
  return (
    <article className="rounded-lg border border-ink-100 bg-white p-4 shadow-sm" aria-labelledby={`result-${primary.product_id}`}>
      <div className="flex flex-col gap-4 sm:flex-row">
        <ProductImage result={primary} />
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 id={`result-${primary.product_id}`} className="text-base font-semibold text-ink-900">
              {primary.title}
            </h3>
            <StatusBadge status={primary.match_status} compact />
          </div>
          <p className="text-sm text-ink-600">{primary.notice_title}</p>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs uppercase text-ink-500">Recall date</dt>
              <dd>{formatDate(primary.recall_date)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-ink-500">Recall number</dt>
              <dd>{primary.recall_number ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase text-ink-500">Model(s) in notice</dt>
              <dd className="font-mono text-xs">{primary.model_display.length ? primary.model_display.join(", ") : "Not listed"}</dd>
            </div>
          </dl>
          {primary.hazard_summary ? (
            <p className="text-sm">
              <span className="font-medium">Hazard: </span>
              {primary.hazard_summary}
            </p>
          ) : null}
          {missing.length ? (
            <div className="text-sm text-amber-900">
              <span className="font-medium">To verify: </span>
              {missing.map((field, index) => (
                <span key={field}>
                  {index ? ", " : ""}
                  {onRefine && ["model", "serial", "purchase_date", "brand", "upc"].includes(field) ? (
                    <button type="button" className="underline" onClick={() => onRefine(field)}>
                      add {fieldLabel(field).toLowerCase()}
                    </button>
                  ) : (
                    fieldLabel(field)
                  )}
                </span>
              ))}
            </div>
          ) : null}
          <div className="flex flex-wrap gap-3 pt-1 text-sm">
            {primary.source_url ? (
              <a href={primary.source_url} target="_blank" rel="noreferrer" className="rounded-md bg-ink-900 px-3 py-1.5 font-medium text-white hover:bg-ink-800">
                Review official notice
              </a>
            ) : (
              <span className="text-ink-500">Official link unavailable</span>
            )}
            <Link href={`/recalls/${primary.recall_id}`} className="rounded-md border border-ink-200 px-3 py-1.5 hover:bg-ink-50">
              Notice details
            </Link>
            <button
              type="button"
              aria-expanded={open}
              aria-controls={`why-${primary.product_id}`}
              onClick={() => setOpen((value) => !value)}
              className="rounded-md border border-ink-200 px-3 py-1.5 hover:bg-ink-50"
            >
              {open ? "Hide" : "Why this matched"}
            </button>
          </div>
          {open ? (
            <div id={`why-${primary.product_id}`} className="border-t border-ink-100 pt-3">
              <WhyMatched result={primary} />
            </div>
          ) : null}
          {results.length > 1 ? (
            <details className="text-sm">
              <summary className="cursor-pointer text-ink-700">{results.length - 1} more product variant(s) in this notice</summary>
              <ul className="mt-2 space-y-1">
                {results.slice(1).map((variant) => (
                  <li key={variant.product_id} className="flex flex-wrap items-center gap-2">
                    <span>{variant.title}</span>
                    <StatusBadge status={variant.match_status} compact />
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      </div>
    </article>
  );
}
