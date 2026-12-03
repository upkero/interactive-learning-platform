import { afterEach, describe, expect, it, vi } from "vitest";
import { unwrap } from "../errors";
import { apiClient } from "../client";

vi.mock("@/shared/config/env", () => ({ apiOrigin: "https://api.example" }));

describe("API transport", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("requests GET /me from the API origin with credentials and the URL locale", async () => {
    window.history.replaceState(null, "", "/en/materials");
    const fetch = vi.fn(() => Promise.resolve(Response.json({})));
    vi.stubGlobal("fetch", fetch);
    await unwrap(apiClient.GET("/api/v1/me"));
    expect(fetch).toHaveBeenCalledTimes(1);
    const [request] = vi.mocked(globalThis.fetch).mock.calls[0];
    const apiRequest = request as Request;
    expect(apiRequest.url).toBe("https://api.example/api/v1/me");
    expect(apiRequest.credentials).toBe("include");
    expect(apiRequest.headers.get("Accept-Language")).toBe("en");
  });

  it("keeps a plain-text 503's HTTP status and classifies fetch failures separately", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(new Response("Unavailable", { status: 503 }))
      .mockRejectedValueOnce(new TypeError("Load failed"));
    vi.stubGlobal("fetch", fetch);
    await expect(unwrap(apiClient.GET("/api/v1/me"))).rejects.toMatchObject({
      status: 503,
      code: "unknown_error",
    });
    await expect(unwrap(apiClient.GET("/api/v1/me"))).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
  });
});
