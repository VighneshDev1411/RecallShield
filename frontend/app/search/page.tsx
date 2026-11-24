import type { Metadata } from "next";
import { Suspense } from "react";
import { SearchWorkspace } from "@/components/SearchWorkspace";

export const metadata: Metadata = { title: "Search" };

export default function SearchPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Search recall notices</h1>
        <p className="mt-1 text-sm text-ink-600">Combine words, a photo and identifiers. Public search never requires signing in.</p>
      </div>
      <Suspense fallback={<p role="status">Loading search…</p>}>
        <SearchWorkspace />
      </Suspense>
    </div>
  );
}
