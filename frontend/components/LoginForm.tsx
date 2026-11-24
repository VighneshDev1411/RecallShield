"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { apiRequest, describeError } from "@/lib/api";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("demo@recallshield.local");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiRequest("/api/v1/auth/login", { method: "POST", json: { email, password } });
      const next = params.get("next");
      router.push(next && next.startsWith("/") && !next.startsWith("//") ? next : "/inventory");
      router.refresh();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-lg border border-ink-100 bg-white p-5">
      <label className="block text-sm font-medium">
        Email
        <input type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal" />
      </label>
      <label className="block text-sm font-medium">
        Password
        <input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal" />
      </label>
      {error ? <p role="alert" className="text-sm text-warn-800">{error}</p> : null}
      <button type="submit" disabled={busy} className="w-full rounded-md bg-ink-900 px-4 py-2 font-medium text-white hover:bg-ink-800 disabled:opacity-60">
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
