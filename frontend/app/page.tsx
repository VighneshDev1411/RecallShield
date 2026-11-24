import Link from "next/link";
import { FreshnessNotice } from "@/components/FreshnessNotice";

export const dynamic = "force-dynamic";

const MODES = [
  { href: "/search?mode=describe", title: "Describe it", body: "Words you remember: colour, size, what it does." },
  { href: "/search?mode=photo", title: "Photo", body: "Compare your photo with official recall images." },
  { href: "/search?mode=identifier", title: "Model or UPC", body: "Exact identifiers are matched against notice text." },
  { href: "/search?mode=receipt", title: "Receipt line", body: "Search one line from a receipt; nothing is stored." },
];

export default function HomePage() {
  return (
    <div className="space-y-10">
      <section className="space-y-5 pt-4">
        <p className="text-sm font-medium uppercase tracking-wide text-ink-500">U.S. CPSC consumer product recalls</p>
        <h1 className="max-w-3xl text-3xl font-semibold leading-tight text-ink-900 sm:text-4xl">
          Find official recall notices from an incomplete description, a photo, or a model number.
        </h1>
        <p className="max-w-2xl text-ink-700">
          RecallShield separates <strong>finding similar products</strong> from <strong>checking whether a notice applies</strong>. Each
          result shows which details matched the official criteria, which are unknown, and what to verify with the manufacturer.
        </p>
        <form action="/search" className="flex max-w-2xl flex-col gap-2 sm:flex-row" role="search">
          <input type="hidden" name="mode" value="describe" />
          <label htmlFor="home-query" className="sr-only">Describe the product</label>
          <input
            id="home-query"
            name="q"
            required
            maxLength={500}
            placeholder="small black portable charger"
            className="flex-1 rounded-md border border-ink-200 bg-white px-4 py-3"
          />
          <button type="submit" className="rounded-md bg-ink-900 px-5 py-3 font-medium text-white hover:bg-ink-800">
            Search
          </button>
        </form>
      </section>
      <section aria-labelledby="modes-heading">
        <h2 id="modes-heading" className="mb-3 text-lg font-semibold">Ways to search</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {MODES.map((mode) => (
            <li key={mode.href}>
              <Link href={mode.href} className="block h-full rounded-lg border border-ink-100 bg-white p-4 hover:border-ink-300">
                <span className="font-medium text-ink-900">{mode.title}</span>
                <span className="mt-1 block text-sm text-ink-600">{mode.body}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
      <FreshnessNotice />
      <section className="grid gap-4 text-sm text-ink-700 md:grid-cols-3">
        <div className="rounded-lg border border-ink-100 bg-white p-4">
          <h2 className="font-semibold text-ink-900">Potential match ≠ recalled</h2>
          <p className="mt-1">Similar wording or photos only suggest a notice to check. Many recalls cover specific models, serials or dates.</p>
        </div>
        <div className="rounded-lg border border-ink-100 bg-white p-4">
          <h2 className="font-semibold text-ink-900">No match ≠ safe</h2>
          <p className="mt-1">The index covers a dated snapshot of CPSC notices. Always confirm on the official notice or with the manufacturer.</p>
        </div>
        <div className="rounded-lg border border-ink-100 bg-white p-4">
          <h2 className="font-semibold text-ink-900">Track what you own</h2>
          <p className="mt-1">
            Add products to a private <Link className="underline" href="/inventory">inventory</Link> and get in-app alerts when a newly
            ingested notice lists the same identifier.
          </p>
        </div>
      </section>
    </div>
  );
}
