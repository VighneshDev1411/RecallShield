import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, apiRequest, appendImage, describeError, isAbort } from "./api";
import type { PickedImage, SearchMetadata, SearchMode, SearchResponse } from "./types";

export type Refinement = {
  brand: string;
  model: string;
  upc: string;
  serial: string;
  purchaseDate: string;
  region: string;
};

export type SearchDraft = {
  mode: SearchMode;
  text: string;
  refinement: Refinement;
  image: PickedImage | null;
  suggestedModel: string | null;
};

export const MIN_PROGRESS_MS = 700;

export const EMPTY_REFINEMENT: Refinement = { brand: "", model: "", upc: "", serial: "", purchaseDate: "", region: "US" };

export const EMPTY_DRAFT: SearchDraft = {
  mode: "describe",
  text: "",
  refinement: EMPTY_REFINEMENT,
  image: null,
  suggestedModel: null,
};

export function hasSearchInput(draft: SearchDraft): boolean {
  const r = draft.refinement;
  return Boolean(
    draft.text.trim() ||
      (draft.mode === "photo" && draft.image) ||
      r.model.trim() ||
      r.upc.trim() ||
      r.brand.trim() ||
      draft.suggestedModel,
  );
}

export function buildMetadata(draft: SearchDraft): SearchMetadata {
  const r = draft.refinement;
  const model = r.model.trim();
  return {
    query_text: draft.text.trim(),
    confirmed_brand: r.brand.trim() || null,
    confirmed_model: model || null,
    confirmed_upc: r.upc.trim() || null,
    confirmed_serial: r.serial.trim() || null,
    suggested_model: model ? null : draft.suggestedModel,
    purchase_date: r.purchaseDate || null,
    region: r.region.trim() || null,
    top_k: 10,
    receipt_line: draft.mode === "receipt",
  };
}

export function describeDraft(draft: SearchDraft): string {
  const r = draft.refinement;
  const parts = [draft.text.trim(), r.brand.trim(), r.model.trim(), r.upc.trim()].filter(Boolean);
  if (draft.mode === "photo" && draft.image) parts.unshift("Photo");
  return parts.join(" · ") || "Your search";
}

type SearchState = {
  draft: SearchDraft;
  setDraft: (update: (draft: SearchDraft) => SearchDraft) => void;
  response: SearchResponse | null;
  loading: boolean;
  error: string | null;
  submitted: SearchDraft | null;
  run: (override?: Partial<SearchDraft>) => Promise<boolean>;
  cancel: () => void;
  recent: string[];
};

const SearchContext = createContext<SearchState | null>(null);

export function SearchProvider({ children }: { children: ReactNode }) {
  const [draft, setDraftState] = useState<SearchDraft>(EMPTY_DRAFT);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState<SearchDraft | null>(null);
  const [recent, setRecent] = useState<string[]>([]);
  const controllerRef = useRef<AbortController | null>(null);
  const draftRef = useRef(draft);

  const setDraft = useCallback((update: (current: SearchDraft) => SearchDraft) => {
    setDraftState((current) => {
      const next = update(current);
      draftRef.current = next;
      return next;
    });
  }, []);

  const cancel = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    setLoading(false);
  }, []);

  const run = useCallback(async (override?: Partial<SearchDraft>) => {
    const effective = { ...draftRef.current, ...override };
    if (override) {
      draftRef.current = effective;
      setDraftState(effective);
    }
    if (!hasSearchInput(effective)) {
      setError("Describe the product, choose a photo, or add a model or UPC.");
      return false;
    }
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setSubmitted(effective);
    setLoading(true);
    setError(null);
    setResponse(null);
    const form = new FormData();
    form.append("metadata", JSON.stringify(buildMetadata(effective)));
    if (effective.mode === "photo" && effective.image) await appendImage(form, "image", effective.image);
    try {
      const [result] = await Promise.all([
        apiRequest<SearchResponse>("/api/v1/search", { method: "POST", form, signal: controller.signal }),
        new Promise((resolve) => setTimeout(resolve, MIN_PROGRESS_MS)),
      ]);
      if (controllerRef.current !== controller) return true;
      setResponse(result);
      const label = effective.text.trim() || effective.refinement.model.trim() || effective.refinement.upc.trim();
      if (label) setRecent((items) => [label, ...items.filter((item) => item !== label)].slice(0, 6));
    } catch (caught) {
      if (isAbort(caught)) return true;
      setError(
        caught instanceof ApiError && caught.status === 503
          ? `${describeError(caught)}. No results were produced, so this is not a "no match".`
          : describeError(caught),
      );
    } finally {
      if (controllerRef.current === controller) setLoading(false);
    }
    return true;
  }, []);

  const value = useMemo(
    () => ({ draft, setDraft, response, loading, error, submitted, run, cancel, recent }),
    [draft, setDraft, response, loading, error, submitted, run, cancel, recent],
  );

  return <SearchContext.Provider value={value}>{children}</SearchContext.Provider>;
}

export function useSearch(): SearchState {
  const context = useContext(SearchContext);
  if (!context) throw new Error("useSearch must be used inside SearchProvider");
  return context;
}
