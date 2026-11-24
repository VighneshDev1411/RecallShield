import type { Metadata } from "next";
import Link from "next/link";
import { SiteHeader } from "@/components/SiteHeader";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "RecallShield", template: "%s · RecallShield" },
  description: "Discover official U.S. CPSC product recall notices and the details you need to verify them.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="flex min-h-screen flex-col">
        <a href="#main" className="skip-link">
          Skip to content
        </a>
        <SiteHeader />
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
          {children}
        </main>
        <footer className="border-t border-ink-100 bg-white/60">
          <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm text-ink-600 sm:px-6 md:flex-row md:justify-between">
            <p>
              Discovery assistance only. Results are not official determinations, and no match does not mean a product is safe.
            </p>
            <p>
              Source:{" "}
              <a className="underline" href="https://www.cpsc.gov/Recalls" rel="noreferrer" target="_blank">
                U.S. CPSC recalls
              </a>{" "}
              · <Link className="underline" href="/research">Research</Link>
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
