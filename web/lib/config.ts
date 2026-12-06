export const DEFAULT_API_URL = "http://127.0.0.1:8000";

export function normalizeBaseUrl(value: string | null | undefined): string {
  const trimmed = (value ?? "").trim().replace(/\/+$/, "");
  if (!trimmed) return DEFAULT_API_URL;
  return /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
}

export function initialApiUrl(): string {
  return normalizeBaseUrl(process.env.EXPO_PUBLIC_API_URL);
}

export function absoluteUrl(base: string, path: string | null | undefined): string | null {
  if (!path) return null;
  if (/^https?:\/\//i.test(path)) return path;
  return `${normalizeBaseUrl(base)}${path.startsWith("/") ? "" : "/"}${path}`;
}

export type DemoAccount = { email: string; password: string };

export function demoAccountFrom(email: string | undefined, password: string | undefined): DemoAccount | null {
  const e = (email ?? "").trim();
  return e && password ? { email: e, password } : null;
}

export const DEMO_ACCOUNT = demoAccountFrom(process.env.EXPO_PUBLIC_DEMO_EMAIL, process.env.EXPO_PUBLIC_DEMO_PASSWORD);

export const AUTO_SIGN_IN = DEMO_ACCOUNT !== null;
