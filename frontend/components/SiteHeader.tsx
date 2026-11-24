"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import type { Me } from "@/lib/types";

const NAV = [
  { href: "/search", label: "Search" },
  { href: "/inventory", label: "Inventory" },
  { href: "/notifications", label: "Alerts" },
  { href: "/research", label: "Research" },
];

export function SiteHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    apiRequest<Me>("/api/v1/me", { signal: controller.signal })
      .then(setMe)
      .catch(() => setMe(null));
    return () => controller.abort();
  }, [pathname]);

  async function signOut() {
    await apiRequest("/api/v1/auth/logout", { method: "POST" }).catch(() => undefined);
    setMe(null);
    router.push("/");
    router.refresh();
  }

  return (
    <header className="border-b border-ink-100 bg-white">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 font-semibold text-ink-900">
          <span aria-hidden="true" className="grid h-8 w-8 place-items-center rounded-md bg-ink-900 text-sm text-white">
            RS
          </span>
          RecallShield
        </Link>
        <nav aria-label="Primary" className="flex flex-1 flex-wrap gap-1 text-sm">
          {NAV.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-2 ${active ? "bg-ink-100 font-medium text-ink-900" : "text-ink-600 hover:bg-ink-50"}`}
              >
                {item.label}
                {item.href === "/notifications" && me && me.unread_notifications > 0 ? (
                  <span className="ml-1.5 rounded-full bg-warn-600 px-1.5 text-xs text-white">
                    {me.unread_notifications}
                    <span className="sr-only"> unread</span>
                  </span>
                ) : null}
              </Link>
            );
          })}
        </nav>
        <div className="text-sm">
          {me ? (
            <span className="flex items-center gap-3">
              <span className="hidden text-ink-600 sm:inline">{me.email}</span>
              <button type="button" onClick={signOut} className="rounded-md border border-ink-200 px-3 py-1.5 hover:bg-ink-50">
                Sign out
              </button>
            </span>
          ) : (
            <Link href="/login" className="rounded-md border border-ink-200 px-3 py-1.5 hover:bg-ink-50">
              Sign in
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
