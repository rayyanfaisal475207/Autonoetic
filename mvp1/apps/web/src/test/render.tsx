import { createApiClient } from "@autonoetic/api-client";
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { makeQueryClient } from "@/components/providers";
import { setApiClient } from "@/lib/api";

export interface Call {
  method: string;
  path: string;
  query: URLSearchParams;
  body: unknown;
  idempotencyKey: string | null;
  headers: Headers;
}

type Reply = { status: number; body?: unknown };

/** Route API calls to canned replies and record them. */
export function mockApi(routes: Record<string, Reply | ((call: Call) => Reply)>) {
  const calls: Call[] = [];
  const fetch = async (request: Request) => {
    const url = new URL(request.url);
    const text = await request.text();
    const call: Call = {
      method: request.method,
      path: url.pathname,
      query: url.searchParams,
      body: text ? JSON.parse(text) : undefined,
      idempotencyKey: request.headers.get("Idempotency-Key"),
      headers: request.headers,
    };
    calls.push(call);
    const route = routes[`${request.method} ${url.pathname}`];
    const reply = typeof route === "function" ? route(call) : (route ?? { status: 404, body: { status: 404, code: "not_found" } });
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
      status: reply.status,
      headers: { "content-type": "application/json" },
    });
  };
  setApiClient(
    createApiClient({ baseUrl: "http://localhost:3000", fetch: fetch as unknown as typeof globalThis.fetch }),
  );
  return calls;
}

export const router = { replace: vi.fn(), push: vi.fn(), refresh: vi.fn(), back: vi.fn(), prefetch: vi.fn() };
export const search = { value: new URLSearchParams() };

vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/",
  useSearchParams: () => search.value,
}));

export function renderWithQuery(ui: ReactElement) {
  const client = makeQueryClient();
  client.setDefaultOptions({ queries: { retry: false }, mutations: { retry: false } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}
