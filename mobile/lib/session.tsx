import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Platform } from "react-native";
import { ApiError, apiRequest, getApiBaseUrl, setApiBaseUrl } from "./api";
import { initialApiUrl, normalizeBaseUrl } from "./config";
import type { Me } from "./types";

const API_URL_KEY = "recallshield.api_url";

type SessionState = {
  me: Me | null;
  ready: boolean;
  apiUrl: string;
  unread: number;
  refresh: () => Promise<Me | null>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setUnread: (value: number) => void;
  updateApiUrl: (value: string) => Promise<void>;
};

const SessionContext = createContext<SessionState | null>(null);

async function readStoredUrl(): Promise<string | null> {
  if (Platform.OS === "web") return null;
  try {
    return await SecureStore.getItemAsync(API_URL_KEY);
  } catch {
    return null;
  }
}

async function writeStoredUrl(value: string | null): Promise<void> {
  if (Platform.OS === "web") return;
  if (value === null) await SecureStore.deleteItemAsync(API_URL_KEY);
  else await SecureStore.setItemAsync(API_URL_KEY, value);
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [apiUrl, setApiUrl] = useState(getApiBaseUrl());
  const [unread, setUnread] = useState(0);

  const refresh = useCallback(async () => {
    try {
      const current = await apiRequest<Me>("/api/v1/me");
      setMe(current);
      setUnread(current.unread_notifications);
      return current;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setMe(null);
        setUnread(0);
      }
      return null;
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const stored = await readStoredUrl();
      if (stored && !cancelled) {
        setApiBaseUrl(stored);
        setApiUrl(getApiBaseUrl());
      }
      await refresh();
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const login = useCallback(
    async (email: string, password: string) => {
      await apiRequest("/api/v1/auth/login", { method: "POST", json: { email, password } });
      await refresh();
    },
    [refresh],
  );

  const logout = useCallback(async () => {
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
    } finally {
      setMe(null);
      setUnread(0);
    }
  }, []);

  const updateApiUrl = useCallback(
    async (value: string) => {
      const normalized = normalizeBaseUrl(value);
      setApiBaseUrl(normalized);
      setApiUrl(normalized);
      await writeStoredUrl(normalized === initialApiUrl() ? null : normalized);
      setMe(null);
      await refresh();
    },
    [refresh],
  );

  const value = useMemo(
    () => ({ me, ready, apiUrl, unread, refresh, login, logout, setUnread, updateApiUrl }),
    [me, ready, apiUrl, unread, refresh, login, logout, updateApiUrl],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionState {
  const context = useContext(SessionContext);
  if (!context) throw new Error("useSession must be used inside SessionProvider");
  return context;
}
