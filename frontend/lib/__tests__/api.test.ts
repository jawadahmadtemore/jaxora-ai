import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, clearTokens, storeTokens } from "../api";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => { vi.restoreAllMocks(); clearTokens(); });

describe("api client refresh-cookie flow", () => {
  it("refreshes via cookie on 401 and retries once", async () => {
    storeTokens({
      access_token: "old", refresh_token: "ignored-by-client",
      token_type: "bearer", expires_in: 60,
      user: { id: 1, email: "a@b.c", display_name: null, role: "user",
              plan: "free", language: "en", is_active: true,
              created_at: null },
    });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(401, { detail: "expired" }))
      .mockResolvedValueOnce(jsonResponse(200, {
        access_token: "new", refresh_token: "rotated",
        token_type: "bearer", expires_in: 60,
        user: { id: 1, email: "a@b.c", display_name: null, role: "user",
                plan: "free", language: "en", is_active: true,
                created_at: null },
      }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);

    const result = await api<{ ok: boolean }>("/auth/me");
    expect(result.ok).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const refreshCall = fetchMock.mock.calls[1];
    expect(String(refreshCall[0])).toContain("/auth/refresh");
    expect(refreshCall[1].credentials).toBe("include");
    // No refresh token is ever sent in the body by the web client.
    expect(refreshCall[1].body).toBe(JSON.stringify({}));
    const retryCall = fetchMock.mock.calls[2];
    expect(retryCall[1].headers.Authorization).toBe("Bearer new");
    expect(retryCall[1].credentials).toBe("include");
  });

  it("surfaces structured mfa_required detail", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(401, {
      detail: { message: "Two-factor code required", mfa_required: true },
    })));
    await expect(api("/auth/login", {
      method: "POST", auth: false, body: { email: "a@b.c", password: "x" },
    })).rejects.toMatchObject({ status: 401, mfaRequired: true });
    await expect(api("/auth/login", {
      method: "POST", auth: false, body: {},
    })).rejects.toBeInstanceOf(ApiError);
  });
});
