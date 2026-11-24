import { channelLabel, formatMs } from "@/lib/format";
import type { SearchResponse } from "@/lib/types";

export function TraceInspector({ response }: { response: SearchResponse }) {
  const timings = Object.entries(response.timings_ms);
  return (
    <section aria-labelledby="inspector-heading" className="space-y-4 rounded-lg border border-ink-100 bg-white p-4 text-sm">
      <div>
        <h2 id="inspector-heading" className="font-semibold">Retrieval trace</h2>
        <p className="text-xs text-ink-500">
          Trace <span className="font-mono">{response.trace_id.slice(0, 12)}</span> · planner branch{" "}
          <strong>{response.planner_branch.replaceAll("_", " ")}</strong> · strategy {response.strategy}
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <caption className="sr-only">Channels used for this search</caption>
          <thead className="text-xs uppercase text-ink-500">
            <tr>
              <th scope="col" className="py-1 pr-2">Channel</th>
              <th scope="col" className="py-1 pr-2">Depth</th>
              <th scope="col" className="py-1 pr-2">Weight</th>
              <th scope="col" className="py-1 pr-2">Hits</th>
              <th scope="col" className="py-1 pr-2">Status</th>
              <th scope="col" className="py-1">Latency</th>
            </tr>
          </thead>
          <tbody>
            {response.channels.map((channel) => (
              <tr key={channel.name} className="border-t border-ink-50">
                <th scope="row" className="py-1 pr-2 font-medium">{channelLabel(channel.name)}</th>
                <td className="py-1 pr-2">{channel.depth}{channel.widened ? " (widened)" : ""}</td>
                <td className="py-1 pr-2">{(response.normalized_weights[channel.name] ?? 0).toFixed(2)}</td>
                <td className="py-1 pr-2">{channel.hits}</td>
                <td className={`py-1 pr-2 ${channel.status === "ok" ? "" : "font-medium text-warn-700"}`}>{channel.status}</td>
                <td className="py-1">{formatMs(channel.latency_ms)}</td>
              </tr>
            ))}
            <tr className="border-t border-ink-50">
              <th scope="row" className="py-1 pr-2 font-medium">{channelLabel("exact")}</th>
              <td className="py-1 pr-2" colSpan={2}>{response.exact.queried && (response.exact.queried as string[]).length ? (response.exact.queried as string[]).join(", ") : "not used"}</td>
              <td className="py-1 pr-2">{String(response.exact.matches ?? 0)}</td>
              <td className="py-1 pr-2">{response.exact.truncated ? "truncated" : "ok"}</td>
              <td className="py-1">{formatMs(response.timings_ms.exact_sql)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <dl className="grid grid-cols-2 gap-2">
        <div>
          <dt className="text-xs uppercase text-ink-500">Adaptive widening</dt>
          <dd>{response.widening.triggered ? `yes (${String(response.widening.reason)})` : "not needed"}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase text-ink-500">Stale points discarded</dt>
          <dd>{response.stale_discarded}</dd>
        </div>
      </dl>
      <details>
        <summary className="cursor-pointer text-ink-700">Stage timings</summary>
        <ul className="mt-2 grid grid-cols-2 gap-1 text-xs">
          {timings.map(([stage, value]) => (
            <li key={stage} className="flex justify-between gap-2 border-b border-ink-50">
              <span>{stage.replaceAll("_", " ")}</span>
              <span className="font-mono">{formatMs(value)}</span>
            </li>
          ))}
        </ul>
      </details>
      <p className="text-xs text-ink-500">
        Data snapshot {response.source_snapshot.snapshot_id ?? "unknown"}. Scores are rank evidence only; no confidence percentages are shown by design.
      </p>
    </section>
  );
}
