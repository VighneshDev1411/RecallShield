import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { formatDate, formatDateTime } from "@/lib/format";
import { serverGet } from "@/lib/server";
import type { RecallDetail } from "@/lib/types";

type Params = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { id } = await params;
  const { data } = await serverGet<RecallDetail>(`/api/v1/recalls/${id}`);
  return { title: data?.title ?? "Recall notice" };
}

function List({ title, items }: { title: string; items: unknown }) {
  const values = Array.isArray(items) ? (items as string[]).filter(Boolean) : [];
  if (!values.length) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold uppercase text-ink-500">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
        {values.map((value, index) => (
          <li key={index} className="whitespace-pre-line">{value}</li>
        ))}
      </ul>
    </div>
  );
}

export default async function RecallPage({ params }: Params) {
  const { id } = await params;
  const { data, status } = await serverGet<RecallDetail>(`/api/v1/recalls/${id}`);
  if (!data) {
    if (status === 404 || status === 422) notFound();
    return <p role="alert">The recall service is unavailable. Try again shortly.</p>;
  }
  const details = data.details as Record<string, unknown>;
  return (
    <article className="space-y-8">
      <header className="space-y-3">
        <p className="text-sm text-ink-500">
          <Link href="/search" className="underline">Search</Link> / Recall {data.recall_number ?? data.source_id}
        </p>
        <h1 className="text-2xl font-semibold leading-snug">{data.title}</h1>
        <p className="text-sm text-ink-600">
          Recalled {formatDate(data.recall_date)} · last published {formatDate(data.last_publish_date)} · source revision {data.revision}
          {data.indexed_revision !== data.revision ? " (search index pending)" : ""} · synced {formatDateTime(data.last_synced_at)}
        </p>
        {data.source_url ? (
          <a href={data.source_url} target="_blank" rel="noreferrer" className="inline-block rounded-md bg-ink-900 px-4 py-2 font-medium text-white hover:bg-ink-800">
            Open the official CPSC notice
          </a>
        ) : (
          <p className="text-sm text-amber-900">The official link was missing or rejected during ingestion.</p>
        )}
      </header>
      {data.images.length ? (
        <section aria-labelledby="photos-heading">
          <h2 id="photos-heading" className="mb-3 text-lg font-semibold">Official photos</h2>
          <ul className="flex flex-wrap gap-4">
            {data.images.map((image) => (
              <li key={image.id} className="w-44 text-xs text-ink-600">
                {image.url ? (
                  <img src={image.url} alt={image.caption || "Official recall photo"} className="h-44 w-44 rounded-md border border-ink-100 bg-white object-contain" loading="lazy" />
                ) : (
                  <div className="grid h-44 w-44 place-items-center rounded-md border border-dashed border-ink-200 bg-paper">Not downloaded ({image.fetch_status})</div>
                )}
                <p className="mt-1">{image.caption || "No caption"}</p>
                <p>Association: {image.association_status.replaceAll("_", " ")}</p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <section className="grid gap-6 rounded-lg border border-ink-100 bg-white p-5 md:grid-cols-2">
        <div className="space-y-4">
          <h2 className="text-lg font-semibold">Notice</h2>
          <p className="text-sm leading-relaxed">{data.description}</p>
        </div>
        <div className="space-y-4">
          <List title="Hazard" items={details.hazards} />
          <List title="Remedy" items={details.remedies} />
          <List title="Sold at" items={details.retailers} />
          <List title="Manufacturers" items={details.manufacturers} />
          <List title="Importers" items={details.importers} />
          {typeof details.consumer_contact === "string" && details.consumer_contact ? (
            <div>
              <h3 className="text-sm font-semibold uppercase text-ink-500">Consumer contact</h3>
              <p className="mt-1 text-sm">{details.consumer_contact}</p>
            </div>
          ) : null}
        </div>
      </section>
      <section aria-labelledby="variants-heading" className="space-y-4">
        <h2 id="variants-heading" className="text-lg font-semibold">Products and applicability evidence</h2>
        {data.products.map((product) => (
          <div key={product.id} className="space-y-3 rounded-lg border border-ink-100 bg-white p-5">
            <h3 className="font-semibold">
              {product.name} {product.active ? null : <span className="text-xs text-ink-500">(superseded)</span>}
            </h3>
            <p className="text-sm text-ink-600">
              {product.brand ? `Brand: ${product.brand} · ` : ""}
              {product.category ? `Type: ${product.category} · ` : ""}
              {product.units ? `Units: ${product.units}` : ""}
              {product.is_notice_fallback ? " · notice-level product (no product list in source)" : ""}
            </p>
            {product.identifiers.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[32rem] text-left text-sm">
                  <caption className="mb-1 text-left text-sm font-medium">Identifiers found in the notice</caption>
                  <thead className="text-xs uppercase text-ink-500">
                    <tr>
                      <th scope="col" className="py-1 pr-2">Value</th>
                      <th scope="col" className="py-1 pr-2">Kind</th>
                      <th scope="col" className="py-1 pr-2">Provenance</th>
                      <th scope="col" className="py-1">Trust</th>
                    </tr>
                  </thead>
                  <tbody>
                    {product.identifiers.map((identifier) => (
                      <tr key={`${identifier.kind}-${identifier.normalized_value}`} className="border-t border-ink-50">
                        <td className="py-1 pr-2 font-mono text-xs">{identifier.raw_value}</td>
                        <td className="py-1 pr-2">{identifier.kind}</td>
                        <td className="py-1 pr-2">{identifier.provenance.replaceAll("_", " ")}</td>
                        <td className="py-1">{identifier.trust}{identifier.association === "notice" ? " (notice-level)" : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-ink-600">No model numbers or UPCs could be extracted from this notice.</p>
            )}
            <div>
              <h4 className="text-sm font-medium">Applicability rules</h4>
              {product.rules.length ? (
                <ul className="mt-2 space-y-2 text-sm">
                  {product.rules.map((rule) => (
                    <li key={rule.id} className="rounded-md border border-ink-100 p-3">
                      <p>
                        <span className="font-medium">{rule.kind.replaceAll("_", " ")}</span> · group {rule.group_id} ·{" "}
                        {rule.required ? "required" : "optional"} · review: <strong>{rule.review_status.replaceAll("_", " ")}</strong>
                        {rule.coverage_complete ? "" : " · coverage incomplete"}
                      </p>
                      <p className="mt-1 font-mono text-xs text-ink-600">{JSON.stringify(rule.value)}</p>
                      <blockquote className="mt-1 border-l-2 border-ink-200 pl-2 text-ink-700">{rule.source_excerpt}</blockquote>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-sm text-ink-600">
                  No structured applicability rules. Unknown criteria are treated as unknown, not unrestricted. Verify with the official notice.
                </p>
              )}
            </div>
          </div>
        ))}
      </section>
    </article>
  );
}
