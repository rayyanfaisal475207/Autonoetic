import {
  ApiError,
  NetworkError,
  createApiClient,
  unwrap,
  type ApiClient,
  type components,
} from "@autonoetic/api-client";

export type Me = components["schemas"]["MeResponse"];

let client: ApiClient | undefined;

/** One client per browser tab, talking to this origin's /api proxy. */
export function api(): ApiClient {
  client ??= createApiClient({
    baseUrl: typeof window === "undefined" ? "" : window.location.origin,
  });
  return client;
}

/** Tests replace the client (and so its fetch). */
export function setApiClient(next: ApiClient | undefined): void {
  client = next;
}

export const queryKeys = {
  me: ["me"] as const,
  health: ["health"] as const,
};

export async function fetchMe(): Promise<Me> {
  return unwrap(api().GET("/api/v1/me"));
}

/** A short, user-facing sentence for any error a panel shows. */
export function describeError(error: unknown): string {
  if (error instanceof NetworkError) return "Can't reach Autonoetic. Check your connection and try again.";
  if (error instanceof ApiError) {
    switch (error.code) {
      case "unauthenticated":
        return "Your session ended. Sign in again.";
      case "consent_required":
        return "Accept the product terms to use your data.";
      case "rate_limited":
        return "Too many requests. Wait a moment and try again.";
      case "service_unavailable":
        return error.problem.detail ?? "This service is unavailable right now.";
      default:
        if (error.status >= 500) return "Something went wrong on our side. Try again.";
        return error.problem.detail ?? "The request couldn't be completed.";
    }
  }
  return "Something went wrong. Try again.";
}

export function isUnauthenticated(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export { ApiError, NetworkError, unwrap };
