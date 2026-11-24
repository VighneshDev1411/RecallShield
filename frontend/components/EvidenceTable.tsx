import { OUTCOME_COPY, fieldLabel } from "@/lib/format";
import type { EvidenceItem } from "@/lib/types";

export function EvidenceTable({ evidence, caption }: { evidence: EvidenceItem[] | Record<string, unknown>[]; caption?: string }) {
  const rows = evidence as EvidenceItem[];
  if (!rows.length) {
    return <p className="text-sm text-ink-600">No rule evidence recorded.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[36rem] text-left text-sm">
        {caption ? <caption className="mb-2 text-left text-ink-600">{caption}</caption> : null}
        <thead className="border-b border-ink-100 text-xs uppercase tracking-wide text-ink-500">
          <tr>
            <th scope="col" className="py-2 pr-3">Field</th>
            <th scope="col" className="py-2 pr-3">Your value</th>
            <th scope="col" className="py-2 pr-3">Source criterion</th>
            <th scope="col" className="py-2 pr-3">Outcome</th>
            <th scope="col" className="py-2">Reason</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const outcome = OUTCOME_COPY[row.outcome] ?? OUTCOME_COPY.UNKNOWN!;
            return (
              <tr key={`${row.rule_id ?? row.field}-${index}`} className="border-b border-ink-50 align-top">
                <th scope="row" className="py-2 pr-3 font-medium text-ink-800">{fieldLabel(row.field)}</th>
                <td className="py-2 pr-3 font-mono text-xs">{row.user_value ?? "—"}</td>
                <td className="py-2 pr-3">
                  {row.source_criterion ?? "—"}
                  {row.review_status ? (
                    <span className="mt-1 block text-xs text-ink-500">Rule review: {row.review_status.replaceAll("_", " ")}</span>
                  ) : null}
                </td>
                <td className={`py-2 pr-3 font-medium ${outcome.tone}`}>
                  <span aria-hidden="true">{outcome.icon} </span>
                  {outcome.label}
                </td>
                <td className="py-2">
                  {row.reason}
                  {row.action_url ? (
                    <a className="mt-1 block text-ink-700 underline" href={row.action_url} target="_blank" rel="noreferrer">
                      Manufacturer check page
                    </a>
                  ) : null}
                  {row.source_excerpt ? (
                    <details className="mt-1 text-xs text-ink-600">
                      <summary className="cursor-pointer">Source excerpt</summary>
                      <blockquote className="mt-1 border-l-2 border-ink-200 pl-2">{row.source_excerpt}</blockquote>
                    </details>
                  ) : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
