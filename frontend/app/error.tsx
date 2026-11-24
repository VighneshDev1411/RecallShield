"use client";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <div role="alert" className="space-y-3">
      <h1 className="text-2xl font-semibold">Something went wrong</h1>
      <p>The page could not be displayed. No result was produced, so this is not a statement about any product.</p>
      <button type="button" onClick={reset} className="rounded-md bg-ink-900 px-4 py-2 text-white">Try again</button>
    </div>
  );
}
