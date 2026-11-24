import { statusCopy } from "@/lib/format";

export function StatusBadge({ status, compact = false }: { status: string; compact?: boolean }) {
  const copy = statusCopy(status);
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-sm font-medium ${copy.tone}`}
      title={copy.detail}
      data-status={status}
    >
      <span aria-hidden="true" className="grid h-5 w-5 place-items-center rounded-full border border-current text-xs font-bold">
        {copy.icon}
      </span>
      <span>{copy.label}</span>
      {compact ? null : <span className="sr-only">. {copy.detail}</span>}
    </span>
  );
}
