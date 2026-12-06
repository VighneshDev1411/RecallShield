import { useCallback, useEffect, useRef, useState } from "react";
import { describeError } from "./api";

export type Resource<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
  refreshing: boolean;
  reload: () => Promise<void>;
  refresh: () => Promise<void>;
  setData: (update: (current: T | null) => T | null) => void;
};

export function useResource<T>(load: (() => Promise<T>) | null, deps: readonly unknown[]): Resource<T> {
  const [data, setDataState] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(load));
  const [refreshing, setRefreshing] = useState(false);
  const loadRef = useRef(load);
  const generation = useRef(0);

  useEffect(() => {
    loadRef.current = load;
  });

  const execute = useCallback(async (mode: "load" | "refresh") => {
    const loader = loadRef.current;
    if (!loader) {
      setLoading(false);
      return;
    }
    const ticket = ++generation.current;
    if (mode === "load") setLoading(true);
    else setRefreshing(true);
    try {
      const result = await loader();
      if (ticket !== generation.current) return;
      setDataState(result);
      setError(null);
    } catch (caught) {
      if (ticket !== generation.current) return;
      setError(describeError(caught));
    } finally {
      if (ticket === generation.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void execute("load");
  }, deps);

  const reload = useCallback(() => execute("load"), [execute]);
  const refresh = useCallback(() => execute("refresh"), [execute]);
  const setData = useCallback((update: (current: T | null) => T | null) => setDataState(update), []);

  return { data, error, loading, refreshing, reload, refresh, setData };
}
