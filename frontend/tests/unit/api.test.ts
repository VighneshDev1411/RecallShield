import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, describeError } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

describe("apiRequest", () => {
  it("sends the same-origin client header and parses JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(apiRequest("/api/v1/me")).resolves.toEqual({ ok: true });
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect((init.headers as Record<string, string>)["X-RecallShield-Client"]).toBe("1");
    expect(init.credentials).toBe("same-origin");
  });

  it("raises structured API errors with trace ids", async () => {
    const body = { error: { code: "revision_conflict", message: "Revision conflict", trace_id: "abcdef123456", details: { current_revision: 3 } } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 409 })));
    const error = (await apiRequest("/api/v1/inventory/x", { method: "PATCH", json: {} }).catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
    expect(error.code).toBe("revision_conflict");
    expect(describeError(error)).toContain("trace abcdef12");
  });

  it("reports network failures as a distinct error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const error = (await apiRequest("/api/v1/search").catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("network_error");
  });
});
