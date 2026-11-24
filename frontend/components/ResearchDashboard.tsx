"use client";

import { useEffect, useMemo, useState } from "react";
import { BarChart, ScatterChart } from "@/components/charts";
import { apiRequest, describeError } from "@/lib/api";
import { formatDateTime, formatMetric, formatMs } from "@/lib/format";
import type { RunDetail, RunSummary, StrategyResult } from "@/lib/types";

const PRIMARY_METRICS = ["recall@10", "precision@10", "mrr@10", "ndcg@10"];

function StrategyTable({ strategies }: { strategies: StrategyResult[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[48rem] text-left text-sm">
        <caption className="mb-2 text-left text-ink-600">Strict product-level metrics on the selected split. 95% bootstrap CIs by query group.</caption>
        <thead className="border-b border-ink-100 text-xs uppercase text-ink-500">
          <tr>
            <th scope="col" className="py-2 pr-3">Method</th>
            <th scope="col" className="py-2 pr-3">Subset</th>
            <th scope="col" className="py-2 pr-3">n</th>
            {PRIMARY_METRICS.map((metric) => (
              <th scope="col" key={metric} className="py-2 pr-3">{metric}</th>
            ))}
            <th scope="col" className="py-2 pr-3">p95</th>
            <th scope="col" className="py-2">Unsupported / failed</th>
          </tr>
        </thead>
        <tbody>
          {strategies.map((row) => (
            <tr key={`${row.id}-${row.subset}`} className="border-b border-ink-50">
              <th scope="row" className="py-2 pr-3 font-medium">{row.id} <span className="font-normal text-ink-600">{row.label}</span></th>
              <td className="py-2 pr-3">{row.subset}</td>
              <td className="py-2 pr-3">{row.n_eligible}</td>
              {PRIMARY_METRICS.map((metric) => (
                <td key={metric} className="py-2 pr-3 font-mono text-xs">
                  {formatMetric(row.metrics[metric])}
                  {row.ci?.[metric] ? <span className="block text-ink-500">[{formatMetric(row.ci[metric]![0])}, {formatMetric(row.ci[metric]![1])}]</span> : null}
                </td>
              ))}
              <td className="py-2 pr-3 font-mono text-xs">{formatMs(row.latency_ms?.p95)}</td>
              <td className="py-2">{row.n_unsupported} / {row.n_failed}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GenericTable({ rows, caption }: { rows: Record<string, unknown>[]; caption: string }) {
  if (!rows.length) return null;
  const columns = Object.keys(rows[0]!).filter((key) => typeof rows[0]![key] !== "object");
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <caption className="mb-2 text-left text-ink-600">{caption}</caption>
        <thead className="border-b border-ink-100 text-xs uppercase text-ink-500">
          <tr>{columns.map((column) => <th scope="col" key={column} className="py-2 pr-3">{column.replaceAll("_", " ")}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-b border-ink-50">
              {columns.map((column) => {
                const value = row[column];
                return <td key={column} className="py-1.5 pr-3 font-mono text-xs">{typeof value === "number" ? (Number.isInteger(value) ? value : value.toFixed(4)) : String(value ?? "—")}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RunView({ run }: { run: RunDetail }) {
  const aggregate = run.aggregate ?? {};
  const strategies = (aggregate.strategies ?? []) as StrategyResult[];
  const allQueries = strategies.filter((s) => s.subset === "all_eligible");
  const sweeps = (aggregate.sweeps ?? []) as Record<string, unknown>[];
  const reverse = (aggregate.reverse ?? []) as Record<string, unknown>[];
  const ablations = (aggregate.ablations ?? []) as Record<string, unknown>[];
  const verification = aggregate.verification as Record<string, unknown> | undefined;
  const manifest = run.manifest;
  return (
    <div className="space-y-8">
      <dl className="grid gap-3 rounded-lg border border-ink-100 bg-white p-4 text-sm sm:grid-cols-3">
        {[
          ["Run type", manifest.run_type],
          ["Status", manifest.status],
          ["Created", formatDateTime(manifest.created_at as string)],
          ["Dataset hash", String(manifest.dataset_hash ?? "—").slice(0, 16)],
          ["Corpus fingerprint", String(manifest.corpus_fingerprint ?? "—").slice(0, 16)],
          ["Split", manifest.split],
          ["Queries", (aggregate.sample_counts as Record<string, unknown> | undefined)?.queries_total],
          ["Hardware", (manifest.hardware as Record<string, unknown> | undefined)?.summary],
          ["Seed", manifest.seed],
        ].map(([label, value]) => (
          <div key={String(label)}>
            <dt className="text-xs uppercase text-ink-500">{String(label)}</dt>
            <dd className="break-all">{value === undefined || value === null ? "—" : String(value)}</dd>
          </div>
        ))}
      </dl>
      {allQueries.length ? (
        <BarChart
          title={`Recall@10 by method (n per bar shown in table; orange line = 95% CI)`}
          unit="fraction of relevant products retrieved in top 10"
          max={1}
          bars={allQueries.map((s) => ({ label: `${s.id} ${s.label}`, value: s.metrics["recall@10"] ?? null, low: s.ci?.["recall@10"]?.[0], high: s.ci?.["recall@10"]?.[1] }))}
        />
      ) : null}
      {strategies.length ? <StrategyTable strategies={strategies} /> : null}
      {allQueries.some((s) => s.latency_ms) ? (
        <ScatterChart
          title="Quality versus end-to-end p95 latency (all eligible queries)"
          xLabel="p95 latency (ms)"
          yLabel="Recall@10"
          points={allQueries.filter((s) => s.latency_ms).map((s) => ({ x: s.latency_ms!.p95, y: s.metrics["recall@10"] ?? 0, label: s.id }))}
        />
      ) : null}
      {ablations.length ? <GenericTable rows={ablations} caption="Ablations of the full pipeline (paired differences against P2 on the same queries)" /> : null}
      {verification ? <GenericTable rows={[verification]} caption="Applicability verification on decisive labelled queries" /> : null}
      {sweeps.length ? (
        <>
          <ScatterChart
            title="ANN fidelity versus database p95 latency (fidelity to exact search, not relevance)"
            xLabel="p95 query latency (ms)"
            yLabel="ANN recall@10 vs exact"
            points={sweeps.map((s) => ({ x: Number(s.p95_ms), y: Number(s.ann_recall_at_10), label: `${s.parameter}=${s.value}`, series: String(s.sweep) }))}
          />
          <GenericTable rows={sweeps} caption="Index sweeps" />
        </>
      ) : null}
      {reverse.length ? (
        <>
          <ScatterChart
            title="Reverse matching: affected-item coverage versus candidate budget"
            xLabel="candidate budget per channel"
            yLabel="coverage of labelled affected items"
            points={reverse.map((r) => ({ x: Number(r.budget), y: Number(r.coverage), label: `${r.inventory_size}`, series: `${r.mode} · ${r.inventory_size} items` }))}
          />
          <GenericTable rows={reverse} caption="Reverse benchmark" />
        </>
      ) : null}
      {run.plots.length ? (
        <section className="space-y-3">
          <h3 className="font-semibold">Exported plots</h3>
          <div className="grid gap-4 md:grid-cols-2">
            {run.plots.map((plot) => (
              <img key={plot} src={`/api/v1/research/runs/${run.run_id}/plots/${plot}`} alt={`Plot ${plot} from run ${run.run_id}`} className="rounded-md border border-ink-100 bg-white" />
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

export function ResearchDashboard() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [compareWith, setCompareWith] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ runs: RunSummary[] }>("/api/v1/research/runs")
      .then((payload) => {
        setRuns(payload.runs);
        setSelected(payload.runs[0]?.run_id ?? null);
      })
      .catch((caught) => setError(describeError(caught)));
  }, []);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    apiRequest<RunDetail>(`/api/v1/research/runs/${selected}`)
      .then((result) => active && setDetail(result))
      .catch((caught) => active && setError(describeError(caught)));
    return () => {
      active = false;
    };
  }, [selected]);

  const current = runs?.find((r) => r.run_id === selected);
  const other = runs?.find((r) => r.run_id === compareWith);
  const comparable = useMemo(
    () => Boolean(current && other && current.dataset_hash === other.dataset_hash && current.protocol === other.protocol && current.run_type === other.run_type),
    [current, other],
  );

  if (error) return <p role="alert" className="text-warn-800">{error}</p>;
  if (!runs) return <p role="status">Loading runs…</p>;
  if (!runs.length) {
    return (
      <div className="rounded-lg border border-dashed border-ink-200 p-8 text-center">
        <p className="font-medium">No benchmark run imported yet.</p>
        <p className="mt-1 text-sm text-ink-600">Run <code>make benchmark</code>, <code>make benchmark-index</code> or <code>make benchmark-reverse</code>; completed runs appear here.</p>
      </div>
    );
  }
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-4">
        <label className="text-sm font-medium">
          Run
          <select value={selected ?? ""} onChange={(e) => setSelected(e.target.value)} className="mt-1 block rounded-md border border-ink-200 bg-white px-3 py-2 font-normal">
            {runs.map((run) => (
              <option key={run.run_id} value={run.run_id}>{run.run_type} · {run.label ?? ""} · {run.run_id}{run.status !== "completed" ? ` (${run.status})` : ""}</option>
            ))}
          </select>
        </label>
        <label className="text-sm font-medium">
          Compare with
          <select value={compareWith ?? ""} onChange={(e) => setCompareWith(e.target.value || null)} className="mt-1 block rounded-md border border-ink-200 bg-white px-3 py-2 font-normal">
            <option value="">None</option>
            {runs.filter((run) => run.run_id !== selected).map((run) => (
              <option key={run.run_id} value={run.run_id}>{run.run_type} · {run.run_id}</option>
            ))}
          </select>
        </label>
        {current?.status !== "completed" ? <span className="rounded bg-amber-100 px-2 py-1 text-sm text-amber-900">This run is {current?.status}; results are incomplete.</span> : null}
        {detail?.has_report ? (
          <a className="text-sm underline" href={`/api/v1/research/runs/${selected}/report`} target="_blank" rel="noreferrer">report.md</a>
        ) : null}
      </div>
      {compareWith && other ? (
        <p role="status" className={`rounded-md border p-3 text-sm ${comparable ? "border-ink-200 bg-white" : "border-amber-500 bg-amber-50 text-amber-900"}`}>
          {comparable
            ? `Runs share dataset ${String(current?.dataset_hash).slice(0, 12)} and protocol ${current?.protocol}; metrics are comparable.`
            : "These runs differ in dataset hash, protocol or run type. Differences reflect those changes and are not a like-for-like comparison."}
        </p>
      ) : null}
      {detail && detail.run_id === selected ? <RunView run={detail} /> : <p role="status">Loading run…</p>}
    </div>
  );
}
