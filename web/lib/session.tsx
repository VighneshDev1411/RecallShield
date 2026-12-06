import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import { ApiError, apiRequest, getApiBaseUrl } from "./api";
import { DEMO_ACCOUNT } from "./config";
import type { Me, NotificationItem, NotificationPage } from "./types";

export const ALERT_POLL_MS = 6000;

type SessionState = {
  me: Me | null;
  ready: boolean;
  apiUrl: string;
  unread: number;
  alertsVersion: number;
  incoming: NotificationItem | null;
  lastChecked: Date | null;
  refresh: () => Promise<Me | null>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setUnread: (value: number) => void;
  dismissIncoming: () => void;
};

const SessionContext = createContext<SessionState | null>(null);

export function shouldAnnounce(previous: number | null, next: number): boolean {
  return previous !== null && next > previous;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [apiUrl] = useState(getApiBaseUrl());
  const [unread, setUnreadState] = useState(0);
  const [alertsVersion, setAlertsVersion] = useState(0);
  const [incoming, setIncoming] = useState<NotificationItem | null>(null);
  const [lastChecked, setLastChecked] = useState<Date | null>(null);
  const knownUnread = useRef<number | null>(null);
  const demoBusy = useRef(false);
  const demoFailed = useRef(false);
  const refreshRef = useRef<() => Promise<Me | null>>(async () => null);

  const setUnread = useCallback((value: number) => {
    knownUnread.current = value;
    setUnreadState(value);
  }, []);

  const announceNewest = useCallback(async () => {
    try {
      const page = await apiRequest<NotificationPage>("/api/v1/notifications?limit=1&unread=true");
      const newest = page.items[0];
      if (newest) setIncoming(newest);
    } catch {
      setIncoming(null);
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const current = await apiRequest<Me>("/api/v1/me");
      const previous = knownUnread.current;
      setMe(current);
      setLastChecked(new Date());
      if (previous !== current.unread_notifications) setAlertsVersion((v) => v + 1);
      if (shouldAnnounce(previous, current.unread_notifications)) void announceNewest();
      knownUnread.current = current.unread_notifications;
      setUnreadState(current.unread_notifications);
      return current;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        if (DEMO_ACCOUNT && !demoBusy.current && !demoFailed.current) {
          demoBusy.current = true;
          try {
            await apiRequest("/api/v1/auth/login", { method: "POST", json: DEMO_ACCOUNT });
            const signedIn = await refreshRef.current();
            if (signedIn) return signedIn;
            demoFailed.current = true;
          } catch {
            demoFailed.current = true;
          } finally {
            demoBusy.current = false;
          }
        }
        setMe(null);
        knownUnread.current = null;
        setUnreadState(0);
      }
      return null;
    }
  }, [announceNewest]);
  useEffect(() => {
    refreshRef.current = refresh;
  }, [refresh]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      await refresh();
      if (!cancelled) setReady(true);
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const signedIn = Boolean(me);
  useEffect(() => {
    if (!signedIn) return;
    let timer: ReturnType<typeof setInterval> | null = null;
    const start = () => {
      if (timer === null) timer = setInterval(() => void refresh(), ALERT_POLL_MS);
    };
    const stop = () => {
      if (timer !== null) clearInterval(timer);
      timer = null;
    };
    start();
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        void refresh();
        start();
      } else {
        stop();
      }
    });
    return () => {
      stop();
      subscription.remove();
    };
  }, [signedIn, refresh]);

  const login = useCallback(
    async (email: string, password: string) => {
      await apiRequest("/api/v1/auth/login", { method: "POST", json: { email, password } });
      knownUnread.current = null;
      await refresh();
    },
    [refresh],
  );

  const logout = useCallback(async () => {
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
    } finally {
      setMe(null);
      knownUnread.current = null;
      setUnreadState(0);
      setIncoming(null);
    }
  }, []);

  const dismissIncoming = useCallback(() => setIncoming(null), []);

  const value = useMemo(
    () => ({
      me,
      ready,
      apiUrl,
      unread,
      alertsVersion,
      incoming,
      lastChecked,
      refresh,
      login,
      logout,
      setUnread,
      dismissIncoming,
    }),
    [me, ready, apiUrl, unread, alertsVersion, incoming, lastChecked, refresh, login, logout, setUnread, dismissIncoming],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionState {
  const context = useContext(SessionContext);
  if (!context) throw new Error("useSession must be used inside SessionProvider");
  return context;
}
