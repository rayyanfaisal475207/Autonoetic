import { NetworkError, csrfHeaders, toApiError } from "@/lib/api";

/** Events of `POST /chat/sessions/{id}/messages` (text/event-stream). */
export type StreamEvent =
  | { event: "run.started"; run_id: string; workflow: string }
  | { event: "run.status"; stage: Stage }
  | { event: "answer.delta"; text: string }
  | { event: "answer.citation"; claim_index: number; evidence_id: string }
  | { event: "answer.completed"; message_id: string; grounding: "pass" | "partial" }
  | { event: "answer.abstained"; reason_code: string; missing_slots: string[] }
  | { event: "run.error"; code: string; retryable: boolean };

export type Stage = "retrieving" | "checking_evidence" | "generating" | "verifying";

export const STAGE_TEXT: Record<Stage, string> = {
  retrieving: "Searching your documents and calendar…",
  checking_evidence: "Checking the evidence…",
  generating: "Writing the answer…",
  verifying: "Checking every statement against its source…",
};

/** Plain words for what a question asked that no evidence states (REQ-4.9-07). */
export const SLOT_WORDS: Record<string, string> = {
  time: "the date or time",
  place: "the place",
  person: "who it is",
  amount: "the amount",
  status: "its current status",
  contact: "the contact details",
};

/** The missing slots in words, for an abstention's "Missing:" line. */
export function slotWords(slots: readonly string[] | null | undefined): string[] {
  return (slots ?? []).map((s) => SLOT_WORDS[s] ?? s.replace(/_/g, " "));
}

/** What an abstention means to the user, and the action that would fix it. */
export function abstention(reason: string | null | undefined): { text: string; action?: { href: string; label: string } } {
  switch (reason) {
    case "no_evidence":
    case "no_relevant_evidence":
      return {
        text: "I couldn't find this in your documents or calendar.",
        action: { href: "/documents", label: "Upload a document" },
      };
    case "unsupported":
      return { text: "I couldn't support an answer with your sources, so I'm not giving one." };
    case "conflicting":
      return { text: "Your sources disagree about this. Check them in Memory." };
    case "unclear_question":
      return { text: "I'm not sure what you're asking. Could you rephrase it?" };
    case "model_unavailable": // every step of the model chain failed (REQ-4.22-06)
      return { text: "I can't answer right now because Autonoetic's AI is unavailable. Try again in a few minutes." };
    default:
      return { text: "Your sources don't state this." };
  }
}

/** Split an SSE buffer into complete events; `rest` is an incomplete trailing frame. */
export function parseSse(buffer: string): { events: StreamEvent[]; rest: string } {
  const frames = buffer.replace(/\r\n/g, "\n").split("\n\n");
  const rest = frames.pop() ?? "";
  const events: StreamEvent[] = [];
  for (const frame of frames) {
    const data = frame
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
      .join("\n");
    if (!data) continue; // a comment or keep-alive
    try {
      events.push(JSON.parse(data) as StreamEvent);
    } catch {
      // Ignore a malformed frame rather than abandon the whole answer.
    }
  }
  return { events, rest };
}

/** POST and deliver the streamed events as they arrive. EventSource can't POST, so fetch. */
async function runStream(
  path: string,
  body: unknown,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": crypto.randomUUID(),
        ...csrfHeaders(),
      },
      body: JSON.stringify(body),
      signal,
    });
  } catch (cause) {
    throw new NetworkError(cause);
  }
  if (!response.ok) throw toApiError(response.status, await response.json().catch(() => undefined));
  if (!response.body) {
    for (const event of parseSse(await response.text() + "\n\n").events) onEvent(event);
    return;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const parsed = parseSse(done ? `${buffer}\n\n` : buffer);
    buffer = parsed.rest;
    for (const event of parsed.events) onEvent(event);
    if (done) return;
  }
}

/** Ask a question in a conversation and deliver its events as they arrive. */
export function askStream(
  sessionId: string,
  content: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return runStream(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/messages`, { content }, onEvent, signal);
}

/** Ask limited to some of the user's sources (REQ-4.9-02); none: every usable source. */
export function askStreamFrom(
  sessionId: string,
  content: string,
  sourceIds: readonly string[],
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const body = sourceIds.length ? { content, source_ids: [...sourceIds] } : { content };
  return runStream(`/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/messages`, body, onEvent, signal);
}

/** Answer an answer's question again; the new answer streams like a new one (REQ-4.9-13). */
export function regenerateStream(
  messageId: string,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return runStream(`/api/v1/chat/messages/${encodeURIComponent(messageId)}/regenerate`, {}, onEvent, signal);
}
