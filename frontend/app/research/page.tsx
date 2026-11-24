import type { Metadata } from "next";
import { ResearchDashboard } from "@/components/ResearchDashboard";

export const metadata: Metadata = { title: "Research" };

export default function ResearchPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Research dashboard</h1>
      <p className="max-w-3xl text-sm text-ink-600">
        Every number here is read from a versioned run artifact under <code>artifacts/runs</code>. Retrieval relevance, ANN fidelity and
        applicability verification are reported separately. No chart is drawn without a measured run.
      </p>
      <ResearchDashboard />
    </div>
  );
}
