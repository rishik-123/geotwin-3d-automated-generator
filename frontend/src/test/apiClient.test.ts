import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  apiClient,
  clearStoredAuthToken,
  getStoredAuthToken,
  resolveApiUrl,
  setStoredAuthToken,
} from "../api/client";

describe("API Client & Auth Token Helpers", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("resolves relative and absolute API URLs", () => {
    expect(resolveApiUrl("https://cdn.example.com/model.glb")).toBe(
      "https://cdn.example.com/model.glb"
    );
    expect(resolveApiUrl("/api/v1/jobs/1/model")).toContain("/api/v1/jobs/1/model");
  });

  it("stores, reads, and clears auth token in localStorage", () => {
    expect(getStoredAuthToken()).toBeNull();
    setStoredAuthToken("abc-123");
    expect(getStoredAuthToken()).toBe("abc-123");
    clearStoredAuthToken();
    expect(getStoredAuthToken()).toBeNull();
  });

  it("attaches Bearer authorization header when token is stored", async () => {
    setStoredAuthToken("token-xyz");
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ authenticated: true, username: "admin", role: "admin" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await apiClient.verifySession();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [, init] = fetchMock.mock.calls[0];
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer token-xyz");
  });
});
