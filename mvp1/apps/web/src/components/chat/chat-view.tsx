"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { PanelError, Pending } from "@/components/panel-state";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { api, type ChatMessage, describeError, queryKeys, sendFeedback, unwrap } from "@/lib/api";
import { abstention, askStream, STAGE_TEXT, type Stage, type StreamEvent } from "@/lib/chat";
import { cn } from "@/lib/utils";

type Kind = EvidenceTarget["kind"];

interface Live {
  question: string;
  stage: Stage | null;
  claims: string[];
  citations: { claim: number; ref: string }[];
  abstained: string | null;
  error: string | null;
}

function Chips({
  claim,
  citations,
  numbering,
  onOpen,
}: {
  claim: number;
  citations: { claim: number; ref: string; kind: Kind }[];
  numbering: Map<string, number>;
  onOpen: (ref: string, kind: Kind, label: string) => void;
}) {
  return (
    <>
      {citations
        .filter((c) => c.claim === claim)
        .map((c) => {
          const n = numbering.get(c.ref) ?? 0;
          return (
            <button
              key={c.ref}
              type="button"
              onClick={() => onOpen(c.ref, c.kind, `Citation ${n}`)}
              aria-label={`Citation ${n}: open the evidence`}
              className="mx-0.5 inline-flex min-w-6 items-center justify-center rounded border px-1 text-xs font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              {n}
            </button>
          );
        })}
    </>
  );
}

function Feedback({ messageId }: { messageId: string }) {
  const [sent, setSent] = useState(false);
  const useful = useMutation({
    mutationFn: (type: "relevant" | "not_relevant") =>
      sendFeedback({ target_type: "message", target_id: messageId, feedback_type: type }),
    onSuccess: () => setSent(true),
  });
  if (sent) return <p className="text-xs text-muted-foreground" role="status">Thanks for the feedback.</p>;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span id={`useful-${messageId}`}>Was this useful?</span>
      <Button size="sm" variant="ghost" aria-describedby={`useful-${messageId}`} onClick={() => useful.mutate("relevant")}>
        Yes
      </Button>
      <Button size="sm" variant="ghost" aria-describedby={`useful-${messageId}`} onClick={() => useful.mutate("not_relevant")}>
        No
      </Button>
      {useful.isError ? <span role="alert" className="text-destructive">{describeError(useful.error)}</span> : null}
    </div>
  );
}

function Abstained({ reason }: { reason: string | null | undefined }) {
  const view = abstention(reason);
  return (
    <div className="flex flex-col gap-1 rounded-md border border-dashed p-3 text-sm">
      <p>{view.text}</p>
      {view.action ? (
        <Link href={view.action.href} className="w-fit text-sm underline underline-offset-4">
          {view.action.label}
        </Link>
      ) : null}
    </div>
  );
}

type Open = (ref: string, kind: Kind, label: string, messageId?: string) => void;

function Answer({ message, onOpen }: { message: ChatMessage; onOpen: Open }) {
  if (message.status === "redacted") {
    return <p className="text-sm text-muted-foreground">{message.content}</p>;
  }
  if (message.status === "abstained") return <Abstained reason={message.reason_code} />;
  if (message.status === "error") {
    return <p role="alert" className="text-sm text-destructive">The answer couldn&apos;t be completed. Try asking again.</p>;
  }
  const citations = message.citations.map((c) => ({ claim: c.claim_index, ref: c.evidence_ref, kind: c.evidence_kind as Kind }));
  const numbering = new Map<string, number>();
  for (const c of citations) if (!numbering.has(c.ref)) numbering.set(c.ref, numbering.size + 1);
  const claims = message.claims.length ? message.claims : [message.content];
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm leading-relaxed">
        {claims.map((claim, index) => (
          <span key={index}>
            {claim}
            <Chips
              claim={index}
              citations={citations}
              numbering={numbering}
              onOpen={(ref, kind, label) => onOpen(ref, kind, label, message.id)}
            />{" "}
          </span>
        ))}
      </p>
      {message.grounding === "partial" ? (
        <p className="text-xs text-warning">Some statements were left out because your sources didn&apos;t support them.</p>
      ) : null}
      <Feedback messageId={message.id} />
    </div>
  );
}

function Thread({ sessionId, live, onOpen }: { sessionId: string | null; live: Live | null; onOpen: Open }) {
  const messages = useQuery({
    queryKey: queryKeys.chatMessages(sessionId ?? "none"),
    queryFn: () =>
      unwrap(api().GET("/api/v1/chat/sessions/{chat_session_id}/messages", { params: { path: { chat_session_id: sessionId! } } })),
    enabled: sessionId !== null,
  });
  return (
    <div className="flex flex-col gap-4">
      {messages.isPending && sessionId ? <Pending label="Loading the conversation" /> : null}
      {messages.isError ? <PanelError error={messages.error} onRetry={() => void messages.refetch()} title="The conversation couldn't load" /> : null}
      {(messages.data ?? []).map((message) => (
        <div key={message.id} className={cn("flex flex-col gap-1", message.role === "user" ? "items-end" : "items-start")}>
          <span className="text-xs font-medium text-muted-foreground">{message.role === "user" ? "You" : "Autonoetic"}</span>
          {message.role === "user" ? (
            <p className="max-w-[80%] rounded-md bg-muted px-3 py-2 text-sm">{message.content}</p>
          ) : (
            <div className="max-w-[90%]">
              <Answer message={message} onOpen={onOpen} />
            </div>
          )}
        </div>
      ))}
      {live ? (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col items-end gap-1">
            <span className="text-xs font-medium text-muted-foreground">You</span>
            <p className="max-w-[80%] rounded-md bg-muted px-3 py-2 text-sm">{live.question}</p>
          </div>
          <div className="flex flex-col gap-1" aria-live="polite" aria-busy={!live.abstained && !live.error}>
            <span className="text-xs font-medium text-muted-foreground">Autonoetic</span>
            {live.error ? <p role="alert" className="text-sm text-destructive">{live.error}</p> : null}
            {live.abstained ? <Abstained reason={live.abstained} /> : null}
            {live.claims.length ? <p className="text-sm leading-relaxed">{live.claims.join(" ")}</p> : null}
            {!live.error && !live.abstained && live.stage ? (
              <p role="status" className="text-sm text-muted-foreground">{STAGE_TEXT[live.stage]}</p>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function ChatView() {
  const queryClient = useQueryClient();
  const sessions = useQuery({ queryKey: queryKeys.chatSessions, queryFn: () => unwrap(api().GET("/api/v1/chat/sessions")) });
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [live, setLive] = useState<Live | null>(null);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const sessionId = selected ?? sessions.data?.at(-1)?.id ?? null;

  async function ask(question: string) {
    setBusy(true);
    setLive({ question, stage: null, claims: [], citations: [], abstained: null, error: null });
    try {
      let id = sessionId;
      if (!id) {
        const created = await unwrap(api().POST("/api/v1/chat/sessions", { body: { title: question.slice(0, 80) } }));
        id = created.id;
        setSelected(id);
        await queryClient.invalidateQueries({ queryKey: queryKeys.chatSessions });
      }
      await askStream(id, question, (event: StreamEvent) => {
        setLive((current) => {
          if (!current) return current;
          switch (event.event) {
            case "run.status":
              return { ...current, stage: event.stage };
            case "answer.delta":
              return { ...current, claims: [...current.claims, event.text.trim()] };
            case "answer.citation":
              return { ...current, citations: [...current.citations, { claim: event.claim_index, ref: event.evidence_id }] };
            case "answer.abstained":
              return { ...current, abstained: event.reason_code };
            case "run.error":
              return { ...current, error: "The answer couldn't be completed. Try again." };
            default:
              return current;
          }
        });
      });
      await queryClient.invalidateQueries({ queryKey: queryKeys.chatMessages(id) });
      setLive(null);
    } catch (error) {
      setLive((current) => (current ? { ...current, error: describeError(error) } : current));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Chat</h1>
        <p className="text-sm text-muted-foreground">
          Ask about your documents and calendar. Every answer cites its evidence, or says what is missing.
        </p>
      </div>
      {sessions.isError ? <PanelError error={sessions.error} onRetry={() => void sessions.refetch()} title="Conversations couldn't load" /> : null}
      {sessions.data && sessions.data.length > 1 ? (
        <nav aria-label="Conversations" className="flex flex-wrap gap-2">
          {sessions.data.map((s) => (
            <Button key={s.id} size="sm" variant={s.id === sessionId ? "default" : "outline"} aria-current={s.id === sessionId ? "page" : undefined}
              onClick={() => setSelected(s.id)}>
              {s.title}
            </Button>
          ))}
        </nav>
      ) : null}
      <section aria-label="Conversation" className="min-h-48 rounded-md border p-4">
        {sessionId === null && !live ? (
          <p className="text-sm text-muted-foreground">No questions yet. Try “When is my next deadline?”</p>
        ) : (
          <Thread
            sessionId={sessionId}
            live={live}
            onOpen={(ref, kind, label, messageId) => setTarget({ ref, kind, label, messageId })}
          />
        )}
      </section>
      <form
        className="flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const question = draft.trim();
          if (!question || busy) return;
          setDraft("");
          void ask(question);
        }}
      >
        <Label htmlFor="question">Your question</Label>
        <div className="flex gap-2">
          <textarea
            id="question"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
            rows={2}
            maxLength={2000}
            placeholder="Ask about your documents and calendar…"
            className="flex-1 resize-none rounded-md border bg-background px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-ring"
          />
          <Button type="submit" disabled={busy || !draft.trim()}>
            {busy ? "Answering…" : "Send"}
          </Button>
        </div>
      </form>
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
