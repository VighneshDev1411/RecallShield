const apiInternalUrl = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

export async function serverGet<T>(path: string): Promise<{ data: T | null; status: number }> {
  try {
    const response = await fetch(`${apiInternalUrl}${path}`, { cache: "no-store" });
    if (!response.ok) return { data: null, status: response.status };
    return { data: (await response.json()) as T, status: response.status };
  } catch {
    return { data: null, status: 503 };
  }
}
