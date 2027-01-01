import {
  ApiError,
  NetworkError,
  createApiClient,
  csrfHeaders,
  toApiError,
  unwrap,
  type ApiClient,
  type components,
} from "@autonoetic/api-client";

export type Me = components["schemas"]["MeResponse"];
export type Source = components["schemas"]["SourceOut"];
export type SourcePurpose = components["schemas"]["SourcePurpose"];
export type Profile = components["schemas"]["ProfileOut"];
export type ProfileUpdate = components["schemas"]["ProfileUpdate"];
export type UserSession = components["schemas"]["SessionOut"];
export type Consent = components["schemas"]["ConsentOut"];
export type SignInMethods = components["schemas"]["SignInMethodsOut"];
export type GoogleSignInResult = components["schemas"]["GoogleSignInOut"];
export type DocumentSummary = components["schemas"]["DocumentOut"];
export type DocumentVersion = components["schemas"]["VersionOut"];
export type Upload = components["schemas"]["UploadOut"];
export type BatchUpload = components["schemas"]["BatchUploadOut"];
export type BatchItem = components["schemas"]["BatchItemOut"];
export type Deletion = components["schemas"]["DeletionOut"];
export type Connection = components["schemas"]["ConnectionOut"];
export type ConnectedCalendar = components["schemas"]["CalendarOut"];
export type SyncStatus = components["schemas"]["SyncStatusOut"];
export type CalendarEvent = components["schemas"]["EventOut"];
export type ChatSession = components["schemas"]["ChatSessionOut"];
export type ChatMessage = components["schemas"]["ChatMessageOut"];
export type Fact = components["schemas"]["FactOut"];
export type FactVersion = components["schemas"]["FactVersionOut"];
export type FactEvidence = components["schemas"]["EvidenceOut"];
export type InspectedEvidence = components["schemas"]["InspectedEvidenceOut"];
export type Confirmation = components["schemas"]["ConfirmationOut"];
export type Commitment = components["schemas"]["CommitmentOut"];
export type CommitmentView = components["schemas"]["CommitmentView"];
export type CommitmentState = CommitmentView["state"];
export type ConflictCard = components["schemas"]["ConflictCard"];
export type ConflictVersion = components["schemas"]["CardVersion"];
export type ConflictList = components["schemas"]["ConflictListOut"];
export type FeedbackIn = components["schemas"]["FeedbackIn"];
export type FeedbackOut = components["schemas"]["FeedbackOut"];
export type Trust = components["schemas"]["TrustOut"];
export type Digest = components["schemas"]["DigestOut"];
export type Suggestion = components["schemas"]["SuggestionOut"];
export type CurrentSuggestion = components["schemas"]["CurrentSuggestionOut"];
export type Insight = components["schemas"]["NotificationOut"];
export type InsightFeed = components["schemas"]["FeedOut"];
export type InsightSnooze = components["schemas"]["SnoozeOut"];
export type SnoozeScope = components["schemas"]["SnoozeIn"]["scope"];
export type Person = components["schemas"]["EntitySummaryOut"];
export type PersonDetail = components["schemas"]["EntityDetailOut"];
export type ReviewItem = components["schemas"]["ReviewItemOut"];
export type EvalRun = components["schemas"]["RunOut"];
export type EvalRunDetail = components["schemas"]["RunDetailOut"];
export type EvalCheck = components["schemas"]["CheckOut"];
export type EvalCase = components["schemas"]["CaseResultOut"];
export type EvalProactive = components["schemas"]["ProactiveOut"];
export type EvalProactiveTile = components["schemas"]["ProactiveTileOut"];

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
  sources: ["sources"] as const,
  memoryItems: ["memory", "items"] as const,
  profile: ["profile"] as const,
  sessions: ["sessions"] as const,
  consents: ["consents"] as const,
  signInMethods: ["sign-in-methods"] as const,
  trust: ["feedback-trust"] as const,
  digest: ["digest"] as const,
  documents: ["documents"] as const,
  document: (id: string) => ["documents", id] as const,
  deletions: ["deletions"] as const,
  deletion: (id: string) => ["deletions", id] as const,
  connections: ["connections"] as const,
  events: (start: string, end: string) => ["calendar-events", start, end] as const,
  chatSessions: ["chat-sessions"] as const,
  chatMessages: (id: string) => ["chat-messages", id] as const,
  facts: ["facts"] as const,
  fact: (id: string) => ["facts", id] as const,
  confirmations: ["confirmations"] as const,
  commitments: ["commitments"] as const,
  commitmentList: (view: string, status: string) => ["commitments", "list", view, status] as const,
  conflicts: ["conflicts"] as const,
  suggestion: ["suggestion", "current"] as const,
  suggestions: ["suggestions"] as const,
  notifications: ["notifications"] as const,
  unread: ["notifications-unread"] as const,
  snoozes: ["snoozes"] as const,
  people: (q: string) => ["people", q] as const,
  person: (id: string) => ["people", "one", id] as const,
  identityReview: ["identity-review"] as const,
  evalRuns: ["eval-runs"] as const,
  evalRun: (id: string) => ["eval-runs", id] as const,
};

export async function fetchMe(): Promise<Me> {
  return unwrap(api().GET("/api/v1/me"));
}

export async function fetchConsents(): Promise<Consent[]> {
  return unwrap(api().GET("/api/v1/consents"));
}

/**
 * Product-use consent as the server counts it (REQ-4.1-01): "current" while an active product
 * consent is for the current terms version; "outdated" when the only active ones are for an
 * older version (the terms changed, so data routes answer consent_required until the new
 * version is accepted); "withdrawn" when none is active. While the current version isn't known
 * yet, any active product consent counts as current.
 */
export type ProductConsentState = "current" | "outdated" | "withdrawn";

export function productConsentState(consents: Consent[], currentVersion?: string): ProductConsentState {
  const active = consents.filter((c) => c.consent_type === "product" && c.withdrawn_at == null);
  if (active.length === 0) return "withdrawn";
  if (currentVersion === undefined || active.some((c) => c.version === currentVersion)) return "current";
  return "outdated";
}

export function isConsentRequired(error: unknown): boolean {
  return error instanceof ApiError && error.code === "consent_required";
}

/**
 * A server detail as the user reads it: without a leading machine code ("owner_required: …",
 * "OPTION_NOT_OFFERED: …", which clients may match on), starting with a capital and ending as a
 * sentence.
 */
export function plainDetail(detail: string): string {
  const text = detail.replace(/^[A-Za-z]+(?:_[A-Za-z]+)+:\s*/, "").trim();
  if (!text) return text;
  const sentence = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(sentence) ? sentence : `${sentence}.`;
}

/** A short, user-facing sentence for any error a panel shows. */
export function describeError(error: unknown): string {
  if (error instanceof FeedbackNotSavedError) return error.message;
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
        return error.problem.detail
          ? plainDetail(error.problem.detail)
          : "This service is unavailable right now. Try again in a few minutes.";
      default:
        if (error.status >= 500) return "Something went wrong on our side. Try again.";
        return error.problem.detail ? plainDetail(error.problem.detail) : "That didn't work. Try again.";
    }
  }
  return "Something went wrong. Try again.";
}

export function isUnauthenticated(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export { ApiError, NetworkError, csrfHeaders, toApiError, unwrap };

/**
 * Feedback that was stored but not saved (REQ-4.17-07): every attempt of its handler failed
 * (`dead`), or it is still being retried after the wait. Nothing changed. Sending the same
 * feedback again retries this event rather than storing another.
 */
export class FeedbackNotSavedError extends Error {
  constructor(readonly feedbackId: string) {
    super("Your feedback couldn't be saved. Try again.");
    this.name = "FeedbackNotSavedError";
  }
}

/** How long to wait between looks at a `pending` event: about 15 s in all. */
export const FEEDBACK_POLL_MS = [500, 1000, 2000, 4000, 8000];

const unsaved = new Map<string, string>(); // the feedback, as sent -> its unsaved event's ID

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function settle(out: FeedbackOut, key: string, pollMs: readonly number[]): Promise<FeedbackOut> {
  let current = out;
  for (const wait of pollMs) {
    if (current.handler_status !== "pending") break;
    await sleep(wait);
    current = await unwrap(
      api().GET("/api/v1/feedback/{feedback_id}", { params: { path: { feedback_id: current.id } } }),
    );
  }
  if (current.handler_status === "applied") {
    unsaved.delete(key);
    return current;
  }
  unsaved.set(key, current.id);
  throw new FeedbackNotSavedError(current.id);
}

/**
 * Typed feedback (`POST /feedback`); the client adds the Idempotency-Key. While the event is
 * `pending` the caller's mutation stays pending ("Saving…"): this polls `GET /feedback/{id}`
 * until it is applied, or throws {@link FeedbackNotSavedError} (shown as an error; trying
 * again sends `POST /feedback/{id}/retry` for a dead event). A refusal is an `ApiError`.
 */
export async function sendFeedback(body: FeedbackIn, pollMs: readonly number[] = FEEDBACK_POLL_MS) {
  const key = JSON.stringify(body);
  const earlier = unsaved.get(key);
  if (earlier) {
    const now = await unwrap(
      api().GET("/api/v1/feedback/{feedback_id}", { params: { path: { feedback_id: earlier } } }),
    );
    const again =
      now.handler_status === "dead"
        ? await unwrap(
            api().POST("/api/v1/feedback/{feedback_id}/retry", { params: { path: { feedback_id: earlier } } }),
          )
        : now;
    return settle(again, key, pollMs);
  }
  return settle(await unwrap(api().POST("/api/v1/feedback", { body })), key, pollMs);
}

/** Undo a relevance or convincing rating within ten minutes of giving it (MVP2 10). */
export async function undoFeedback(feedbackId: string) {
  return unwrap(
    api().POST("/api/v1/feedback/{feedback_id}/undo", { params: { path: { feedback_id: feedbackId } } }),
  );
}

/** A rating can be undone until its `undo_until` (ten minutes after it was given). */
export function canUndoRating(rating: FeedbackOut | null | undefined, now: Date = new Date()): boolean {
  return Boolean(rating?.undo_until && new Date(rating.undo_until) > now);
}
