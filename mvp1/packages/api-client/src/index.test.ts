import { describe, expect, it } from "vitest";

import { ApiError, NetworkError, createApiClient, readCsrfToken, unwrap } from "./index";

function recorder(status: number, body: unknown) {
  const requests: Request[] = [];
  const fetch = async (input: Request) => {
    requests.push(input);
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    });
  };
  return { requests, fetch: fetch as unknown as typeof globalThis.fetch };
}

describe("createApiClient", () => {
  it("adds an Idempotency-Key to mutating requests only", async () => {
    const { requests, fetch } = recorder(200, { status: "ok", version: "0", environment: "test" });
    let n = 0;
    const api = createApiClient({ baseUrl: "http://api.test", fetch, newIdempotencyKey: () => `k${++n}` });
    await api.GET("/api/v1/health");
    await api.POST("/api/v1/auth/logout");
    expect(requests[0]?.headers.get("Idempotency-Key")).toBeNull();
    expect(requests[1]?.headers.get("Idempotency-Key")).toBe("k1");
  });

  it("keeps a caller-supplied key, so retries of one action share it", async () => {
    const { requests, fetch } = recorder(204, undefined);
    const api = createApiClient({ baseUrl: "http://api.test", fetch });
    await api.POST("/api/v1/auth/logout", { headers: { "Idempotency-Key": "same" } });
    expect(requests[0]?.headers.get("Idempotency-Key")).toBe("same");
  });

  it("sends cookies", async () => {
    const { requests, fetch } = recorder(200, {});
    await createApiClient({ baseUrl: "http://api.test", fetch }).GET("/api/v1/me");
    expect(requests[0]?.credentials).toBe("include");
  });
});

describe("CSRF token", () => {
  it("echoes the CSRF cookie on mutating requests only", async () => {
    const { requests, fetch } = recorder(204, undefined);
    const api = createApiClient({ baseUrl: "http://api.test", fetch, readCsrfToken: () => "t0k" });
    await api.GET("/api/v1/health");
    await api.POST("/api/v1/auth/logout");
    expect(requests[0]?.headers.get("X-CSRF-Token")).toBeNull();
    expect(requests[1]?.headers.get("X-CSRF-Token")).toBe("t0k");
  });

  it("sends no header when there is no token (signed out)", async () => {
    const { requests, fetch } = recorder(204, undefined);
    const api = createApiClient({ baseUrl: "http://api.test", fetch, readCsrfToken: () => undefined });
    await api.POST("/api/v1/auth/logout");
    expect(requests[0]?.headers.has("X-CSRF-Token")).toBe(false);
  });

  it("reads the token from a cookie string", () => {
    expect(readCsrfToken("a=1; autonoetic_csrf=abc%3D; b=2")).toBe("abc=");
    expect(readCsrfToken("a=1")).toBeUndefined();
    expect(readCsrfToken("")).toBeUndefined();
  });
});

describe("unwrap", () => {
  it("returns data on success", async () => {
    const { fetch } = recorder(200, { status: "ok", version: "1", environment: "test" });
    const api = createApiClient({ baseUrl: "http://api.test", fetch });
    await expect(unwrap(api.GET("/api/v1/health"))).resolves.toMatchObject({ status: "ok" });
  });

  it("turns a problem document into ApiError with its code", async () => {
    const { fetch } = recorder(403, { status: 403, code: "consent_required", detail: "accept the terms" });
    const api = createApiClient({ baseUrl: "http://api.test", fetch });
    const error = await unwrap(api.GET("/api/v1/sources")).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("consent_required");
    expect((error as ApiError).message).toBe("accept the terms");
  });

  it("reports network failures separately", async () => {
    const fetch = (async () => {
      throw new TypeError("offline");
    }) as unknown as typeof globalThis.fetch;
    const api = createApiClient({ baseUrl: "http://api.test", fetch });
    await expect(unwrap(api.GET("/api/v1/me"))).rejects.toBeInstanceOf(NetworkError);
  });
});
