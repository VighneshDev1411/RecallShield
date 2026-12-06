import { Platform } from "react-native";
import { initialApiUrl, normalizeBaseUrl } from "./config";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly traceId: string | null;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, traceId: string | null, details: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.traceId = traceId;
    this.details = details;
  }
}

export type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  json?: unknown;
  form?: FormData;
  signal?: AbortSignal;
  headers?: Record<string, string>;
};

type ErrorBody = { error?: { code?: string; message?: string; details?: unknown; trace_id?: string } };

let baseUrl = initialApiUrl();

export function setApiBaseUrl(value: string): void {
  baseUrl = normalizeBaseUrl(value);
}

export function getApiBaseUrl(): string {
  return baseUrl;
}

export function isAbort(error: unknown): boolean {
  return error instanceof Error && error.name === "AbortError";
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { "X-RecallShield-Client": "1", Accept: "application/json", ...options.headers };
  let body: string | FormData | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form;
  }
  let response: Response;
  try {
    response = await fetch(`${baseUrl}${path}`, {
      method: options.method ?? "GET",
      headers,
      body,
      signal: options.signal,
      credentials: "include",
    });
  } catch (error) {
    if (isAbort(error)) throw error;
    throw new ApiError(0, "network_error", `Could not reach the RecallShield server at ${baseUrl}`, null, null);
  }
  if (response.status === 204) return undefined as T;
  const traceId = response.headers.get("X-Trace-Id");
  const text = await response.text();
  let payload: unknown = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const error = (payload as ErrorBody | null)?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `Request failed with status ${response.status}`,
      error?.trace_id ?? traceId,
      error?.details ?? null,
    );
  }
  return payload as T;
}

export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const suffix = error.traceId ? ` · trace ${error.traceId.slice(0, 8)}` : "";
    return `${error.message}${suffix}`;
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong";
}

export async function appendImage(form: FormData, field: string, image: { uri: string; mimeType: string; fileName: string }): Promise<void> {
  if (Platform.OS === "web") {
    const blob = await (await fetch(image.uri)).blob();
    form.append(field, new Blob([blob], { type: image.mimeType }), image.fileName);
    return;
  }
  form.append(field, { uri: image.uri, name: image.fileName, type: image.mimeType } as unknown as Blob);
}
