"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ResultCard } from "@/components/ResultCard";
import { TraceInspector } from "@/components/TraceInspector";
import { ApiError, apiRequest, describeError } from "@/lib/api";
import { groupByRecall } from "@/lib/format";
import type { OcrResponse, SearchMetadata, SearchResponse } from "@/lib/types";

type Mode = "describe" | "photo" | "identifier" | "receipt";

type Refinement = {
  brand: string;
  model: string;
  upc: string;
  serial: string;
  purchaseDate: string;
  region: string;
};

const MODES: { id: Mode; label: string; hint: string }[] = [
  { id: "describe", label: "Describe it", hint: "Plain words, e.g. small black portable charger" },
  { id: "photo", label: "Photo", hint: "JPG, PNG or WebP up to 10 MB" },
  { id: "identifier", label: "Model / UPC", hint: "Exact identifiers you can read on the product" },
  { id: "receipt", label: "Receipt line", hint: "Paste one product line; nothing is stored" },
];

const EMPTY_REFINEMENT: Refinement = { brand: "", model: "", upc: "", serial: "", purchaseDate: "", region: "US" };

function readParams(params: URLSearchParams): { mode: Mode; text: string; refinement: Refinement } {
  const mode = (params.get("mode") as Mode | null) ?? "describe";
  return {
    mode: MODES.some((m) => m.id === mode) ? mode : "describe",
    text: params.get("q") ?? "",
    refinement: {
      ...EMPTY_REFINEMENT,
      brand: params.get("brand") ?? "",
      model: params.get("model") ?? "",
      upc: params.get("upc") ?? "",
    },
  };
}

export function SearchWorkspace() {
  const params = useSearchParams();
  const router = useRouter();
  const initial = useMemo(() => readParams(new URLSearchParams(params.toString())), [params]);
  const [mode, setMode] = useState<Mode>(initial.mode);
  const [text, setText] = useState(initial.text);
  const [refinement, setRefinement] = useState<Refinement>(initial.refinement);
  const [image, setImage] = useState<File | null>(null);
  const [ocr, setOcr] = useState<OcrResponse | null>(null);
  const [ocrBusy, setOcrBusy] = useState(false);
  const [suggestedModel, setSuggestedModel] = useState<string | null>(null);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(initial.text || initial.refinement.model || initial.refinement.upc));
  const [error, setError] = useState<string | null>(null);
  const [showRefine, setShowRefine] = useState(Boolean(initial.refinement.model || initial.refinement.upc));
  const controllerRef = useRef<AbortController | null>(null);
  const refineRef = useRef<HTMLFieldSetElement | null>(null);
  const resultsRef = useRef<HTMLHeadingElement | null>(null);

  useEffect(() => () => controllerRef.current?.abort(), []);

  const preview = useMemo(() => (image ? URL.createObjectURL(image) : null), [image]);
  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview);
  }, [preview]);

  const runSearch = useCallback(
    async (override?: Partial<Refinement>) => {
      const effective = { ...refinement, ...override };
      const hasInput =
        text.trim() || image || effective.model.trim() || effective.upc.trim() || effective.brand.trim() || suggestedModel;
      if (!hasInput) {
        setError("Enter a description, choose a photo, or add a model or UPC.");
        return;
      }
      controllerRef.current?.abort();
      const controller = new AbortController();
      controllerRef.current = controller;
      setLoading(true);
      setError(null);
      const metadata: SearchMetadata = {
        query_text: text.trim(),
        confirmed_brand: effective.brand.trim() || null,
        confirmed_model: effective.model.trim() || null,
        confirmed_upc: effective.upc.trim() || null,
        confirmed_serial: effective.serial.trim() || null,
        suggested_model: effective.model.trim() ? null : suggestedModel,
        purchase_date: effective.purchaseDate || null,
        region: effective.region || null,
        top_k: 10,
        receipt_line: mode === "receipt",
      };
      const form = new FormData();
      form.set("metadata", JSON.stringify(metadata));
      if (image && mode === "photo") form.set("image", image);
      try {
        const result = await apiRequest<SearchResponse>("/api/v1/search", { method: "POST", form, signal: controller.signal });
        setResponse(result);
        const next = new URLSearchParams();
        next.set("mode", mode);
        if (text.trim()) next.set("q", text.trim());
        if (effective.model.trim()) next.set("model", effective.model.trim());
        if (effective.upc.trim()) next.set("upc", effective.upc.trim());
        if (effective.brand.trim()) next.set("brand", effective.brand.trim());
        router.replace(`/search?${next.toString()}`, { scroll: false });
        requestAnimationFrame(() => resultsRef.current?.focus());
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === "AbortError") return;
        setError(caught instanceof ApiError && caught.status === 503 ? `${describeError(caught)}. No results were produced, so this is not a "no match".` : describeError(caught));
      } finally {
        if (controllerRef.current === controller) setLoading(false);
      }
    },
    [image, mode, refinement, router, suggestedModel, text],
  );

  const initialQuery = useRef(initial);
  useEffect(() => {
    const start = initialQuery.current;
    if (!(start.text || start.refinement.model || start.refinement.upc)) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    const form = new FormData();
    form.set(
      "metadata",
      JSON.stringify({
        query_text: start.text,
        confirmed_brand: start.refinement.brand || null,
        confirmed_model: start.refinement.model || null,
        confirmed_upc: start.refinement.upc || null,
        region: "US",
        top_k: 10,
        receipt_line: start.mode === "receipt",
      } satisfies SearchMetadata),
    );
    apiRequest<SearchResponse>("/api/v1/search", { method: "POST", form, signal: controller.signal })
      .then((result) => setResponse(result))
      .catch((caught) => {
        if (!(caught instanceof DOMException && caught.name === "AbortError")) setError(describeError(caught));
      })
      .finally(() => {
        if (controllerRef.current === controller) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  async function runOcr(file: File) {
    setOcrBusy(true);
    setOcr(null);
    const form = new FormData();
    form.set("image", file);
    try {
      setOcr(await apiRequest<OcrResponse>("/api/v1/ocr", { method: "POST", form }));
    } catch (caught) {
      setOcr({ available: false, lines: [], suggestions: [], note: describeError(caught) });
    } finally {
      setOcrBusy(false);
    }
  }

  function chooseImage(file: File | null) {
    setImage(file);
    setOcr(null);
    setSuggestedModel(null);
  }

  function focusRefine(field: string) {
    setShowRefine(true);
    requestAnimationFrame(() => {
      const target = refineRef.current?.querySelector<HTMLInputElement>(`[name="${field}"]`);
      target?.focus();
    });
  }

  const groups = response ? groupByRecall(response.results) : [];
  const activeMode = MODES.find((m) => m.id === mode)!;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="space-y-6">
        <form
          className="space-y-4 rounded-lg border border-ink-100 bg-white p-4 shadow-sm"
          onSubmit={(event) => {
            event.preventDefault();
            void runSearch();
          }}
          aria-describedby="search-help"
        >
          <div role="tablist" aria-label="Search mode" className="flex flex-wrap gap-2">
            {MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={mode === item.id}
                onClick={() => setMode(item.id)}
                className={`rounded-md px-3 py-1.5 text-sm ${mode === item.id ? "bg-ink-900 text-white" : "border border-ink-200 text-ink-700 hover:bg-ink-50"}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <p id="search-help" className="text-sm text-ink-600">{activeMode.hint}</p>
          {mode === "photo" ? (
            <div className="space-y-3">
              <label className="block text-sm font-medium" htmlFor="photo-input">Product photo</label>
              <input
                id="photo-input"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={(event) => chooseImage(event.target.files?.[0] ?? null)}
                className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-ink-100 file:px-3 file:py-1.5"
              />
              {preview ? (
                <div className="flex flex-wrap items-start gap-4">
                  <img src={preview} alt="Selected product photo preview" className="h-32 w-32 rounded-md border border-ink-100 object-contain" />
                  <div className="space-y-2 text-sm">
                    <p className="text-ink-600">The photo is used only for this search and is not saved.</p>
                    <button type="button" onClick={() => image && runOcr(image)} disabled={ocrBusy} className="rounded-md border border-ink-200 px-3 py-1.5 hover:bg-ink-50 disabled:opacity-60">
                      {ocrBusy ? "Reading text…" : "Read text from photo (optional)"}
                    </button>
                  </div>
                </div>
              ) : null}
              {ocr ? (
                <div className="rounded-md border border-ink-100 bg-paper p-3 text-sm" aria-live="polite">
                  <p className="text-ink-700">{ocr.note}</p>
                  {ocr.suggestions.length ? (
                    <ul className="mt-2 flex flex-wrap gap-2">
                      {ocr.suggestions.map((item) => (
                        <li key={`${item.kind}-${item.value}`}>
                          <button
                            type="button"
                            onClick={() => {
                              if (item.kind === "model") setRefinement((r) => ({ ...r, model: item.value }));
                              else setRefinement((r) => ({ ...r, upc: item.value }));
                              setShowRefine(true);
                            }}
                            className="rounded border border-ink-300 px-2 py-1 font-mono text-xs hover:bg-white"
                            title={item.evidence}
                          >
                            Confirm {item.kind} {item.value}
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : ocr.available ? (
                    <p className="mt-1 text-ink-600">No identifiers detected. Visual search still works.</p>
                  ) : null}
                </div>
              ) : null}
              <label className="block text-sm font-medium" htmlFor="photo-text">Optional description</label>
              <input id="photo-text" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} className="w-full rounded-md border border-ink-200 px-3 py-2" placeholder="e.g. blue baby walker" />
            </div>
          ) : mode === "identifier" ? (
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="text-sm font-medium">
                Brand
                <input value={refinement.brand} onChange={(e) => setRefinement({ ...refinement, brand: e.target.value })} className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal" />
              </label>
              <label className="text-sm font-medium">
                Model number
                <input value={refinement.model} onChange={(e) => setRefinement({ ...refinement, model: e.target.value })} className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-mono font-normal" placeholder="A1263" />
              </label>
              <label className="text-sm font-medium">
                UPC / barcode
                <input value={refinement.upc} onChange={(e) => setRefinement({ ...refinement, upc: e.target.value })} inputMode="numeric" className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-mono font-normal" />
              </label>
              <label className="text-sm font-medium sm:col-span-3">
                Optional description
                <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal" />
              </label>
            </div>
          ) : (
            <div>
              <label htmlFor="query-text" className="block text-sm font-medium">
                {mode === "receipt" ? "Receipt line (one product only)" : "Describe the product"}
              </label>
              <textarea
                id="query-text"
                value={text}
                onChange={(e) => setText(e.target.value)}
                maxLength={500}
                rows={mode === "receipt" ? 2 : 3}
                className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2"
                placeholder={mode === "receipt" ? "ANKER PWRCORE 10K A1263 BLK  27.99" : "small black portable charger"}
              />
              <p className="text-right text-xs text-ink-500">{text.length}/500</p>
            </div>
          )}

          <div>
            <button type="button" aria-expanded={showRefine} aria-controls="refine-panel" onClick={() => setShowRefine((v) => !v)} className="text-sm text-ink-700 underline">
              {showRefine ? "Hide details" : "Add model, serial or purchase date to check evidence"}
            </button>
          </div>
          {showRefine ? (
            <fieldset id="refine-panel" ref={refineRef} className="grid gap-3 rounded-md border border-ink-100 bg-paper p-3 sm:grid-cols-3">
              <legend className="px-1 text-sm font-medium">Details you have confirmed on the product</legend>
              {(
                [
                  ["brand", "Brand", "text"],
                  ["model", "Model", "text"],
                  ["upc", "UPC", "text"],
                  ["serial", "Serial (kept private)", "text"],
                  ["purchase_date", "Purchase date", "date"],
                  ["region", "Region", "text"],
                ] as const
              ).map(([name, label, type]) => {
                const key = (name === "purchase_date" ? "purchaseDate" : name) as keyof Refinement;
                return (
                  <label key={name} className="text-sm">
                    {label}
                    <input
                      name={name}
                      type={type}
                      value={refinement[key]}
                      onChange={(e) => setRefinement({ ...refinement, [key]: e.target.value })}
                      className="mt-1 w-full rounded-md border border-ink-200 bg-white px-2 py-1.5"
                      autoComplete="off"
                    />
                  </label>
                );
              })}
            </fieldset>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={loading} className="rounded-md bg-ink-900 px-4 py-2 font-medium text-white hover:bg-ink-800 disabled:opacity-60">
              {loading ? "Searching…" : "Search recalls"}
            </button>
            {loading ? (
              <button type="button" onClick={() => controllerRef.current?.abort()} className="text-sm underline">
                Cancel
              </button>
            ) : null}
            <span role="status" aria-live="polite" className="text-sm text-ink-600">
              {loading ? "Searching official notices…" : response ? `${response.results.length} candidate products` : ""}
            </span>
          </div>
        </form>

        {error ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-warn-600 bg-warn-50 p-3 text-sm text-warn-800">
            <span>{error}</span>
            <button type="button" onClick={() => void runSearch()} className="rounded-md border border-warn-600 px-3 py-1">
              Retry
            </button>
          </div>
        ) : null}

        {response ? (
          <section aria-labelledby="results-heading" className="space-y-4">
            <h2 id="results-heading" ref={resultsRef} tabIndex={-1} className="text-lg font-semibold">
              Candidate recall notices
            </h2>
            {response.partial ? (
              <div role="status" className="rounded-md border border-amber-500 bg-amber-50 p-3 text-sm text-amber-900">
                Partial results: some retrieval channels were unavailable ({response.channels.filter((c) => c.status !== "ok").map((c) => `${c.name}: ${c.status}`).join(", ") || "time budget"}). Missing candidates are possible.
              </div>
            ) : null}
            {response.warnings.includes("no_exact_identifier_match_showing_semantic_candidates") ? (
              <p className="rounded-md border border-ink-200 bg-white p-3 text-sm">
                No notice lists that exact identifier. Showing similar products instead; similarity is not identity.
              </p>
            ) : null}
            {response.warnings.includes("upc_invalid_used_as_text_only") ? (
              <p className="rounded-md border border-ink-200 bg-white p-3 text-sm">
                That UPC fails the length or check-digit test, so it was used only as search text, not as identifier evidence.
              </p>
            ) : null}
            {groups.length ? (
              groups.map((group) => <ResultCard key={group.recallId} results={group.items} onRefine={focusRefine} />)
            ) : (
              <div className="rounded-lg border border-ink-100 bg-white p-6 text-sm">
                <p className="font-medium">No candidate notices found in the indexed snapshot.</p>
                <p className="mt-1 text-ink-600">
                  This does not mean the product is safe or unrecalled. Try different words, add the model number, or search{" "}
                  <a className="underline" href="https://www.cpsc.gov/Recalls" target="_blank" rel="noreferrer">cpsc.gov/Recalls</a> directly.
                </p>
              </div>
            )}
          </section>
        ) : null}
      </div>
      <aside className="space-y-4 lg:sticky lg:top-4 lg:self-start" aria-label="Search inspector">
        {response ? (
          <TraceInspector response={response} />
        ) : (
          <div className="rounded-lg border border-dashed border-ink-200 p-4 text-sm text-ink-600">
            The retrieval trace appears here after a search: active channels, ranks, exact identifier hits, fusion and timings.
          </div>
        )}
      </aside>
    </div>
  );
}
