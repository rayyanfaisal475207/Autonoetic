"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { ExplanationPanel } from "@/components/chat/explanation-panel";
import { UndoRating } from "@/components/feedback/undo-rating";
import { InfoTypeBadge, Markers } from "@/components/memory/info-type";
import { PanelError, Pending } from "@/components/panel-state";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type ChatMessage, describeError, type FeedbackOut, queryKeys, sendFeedback, unwrap } from "@/lib/api";
import { abstention, askStream, regenerateStream, STAGE_TEXT, type Stage, type StreamEvent } from "@/lib/chat";
import { disclosureText } from "@/lib/explanation";
import { undoneText, USEFUL_TEXT } from "@/lib/feedback";
import { infoTypeLabel, markerView } from "@/lib/memory";
import { cn } from "@/lib/utils";

type Kind = EvidenceTarget["kind"];
type Session = { id: string; title: string; created_at: string };
type Cited = { claim: number; ref: string; kind: Kind; infoType?: string | null; markers?: string[] };

/** "stated fact, may be out of date": what a citation is, for its accessible name. */
function describeCited(c: Cited): string {
  const parts = [infoTypeLabel(c.infoType)?.label.toLowerCase(), ...(c.markers ?? []).map((m) => markerView(m).text.toLowerCase())];
  return parts.filter(Boolean).join(", ");
}

/** The kinds of information behind one statement, and anything to be careful about. */
function ClaimLabels({ cited }: { cited: Cited[] }) {
  const types = [...new Set(cited.map((c) => c.infoType).filter((t): t is string => Boolean(t)))];
  const markers = [...new Set(cited.flatMap((c) => c.markers ?? []))];
  if (!types.length && !markers.length) return null;
  return (
    <span className="mx-1 inline-flex flex-wrap items-center gap-1 align-middle">
      {types.map((t) => (
        <InfoTypeBadge key={t} infoType={t} />
      ))}
      <Markers markers={markers} />
    </span>
  );
}

interface Live {
  question: string;
  /** Answering an earlier question again: the question is already in the thread. */
  regenerating: boolean;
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
  citations: Cited[];
  numbering: Map<string, number>;
  onOpen: (ref: string, kind: Kind, label: string) => void;
}) {
  return (
    <>
      {citations
        .filter((c) => c.claim === claim)
        .map((c) => {
          const n = numbering.get(c.ref) ?? 0;
          const about = describeCited(c);
          return (
            <button
              key={c.ref}
              type="button"
              onClick={() => onOpen(c.ref, c.kind, `Citation ${n}`)}
              aria-label={`Citation ${n}${about ? ` (${about})` : ""}: open the evidence`}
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
  const [sent, setSent] = useState<FeedbackOut | null>(null);
  const [undone, setUndone] = useState<string | null>(null);
  const useful = useMutation({
    mutationFn: (type: "relevant" | "not_relevant") =>
      sendFeedback({ target_type: "message", target_id: messageId, feedback_type: type }),
    onSuccess: (out) => {
      setSent(out);
      setUndone(null);
    },
  });
  if (sent) {
    return (
      <div className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
        <p role="status">Thanks for the feedback.</p>
        <UndoRating
          rating={sent}
          what="this answer"
          onUndone={(restored) => {
            setSent(null);
            setUndone(undoneText(restored, "this answer", USEFUL_TEXT));
          }}
        />
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      {undone ? <p role="status">{undone}</p> : null}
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
type Explain = (messageId: string) => void;

/** Missing access, stale, conflicting: under the answer and never collapsed (wireframe §5). */
function Disclosures({ codes }: { codes: string[] | undefined }) {
  if (!codes?.length) return null;
  return (
    <ul aria-label="About this answer" className="flex flex-col gap-1 text-xs text-warning">
      {codes.map((code) => (
        <li key={code}>{disclosureText(code)}</li>
      ))}
    </ul>
  );
}

function Answer({
  message,
  onOpen,
  onExplain,
  onRegenerate,
}: {
  message: ChatMessage;
  onOpen: Open;
  onExplain: Explain;
  onRegenerate?: () => void;
}) {
  const explainable = message.status === "answered" || message.status === "abstained";
  return (
    <div className="flex flex-col gap-2">
      {message.regenerated_from ? <p className="text-xs text-muted-foreground">Regenerated answer</p> : null}
      <AnswerBody message={message} onOpen={onOpen} />
      <Disclosures codes={message.disclosures} />
      <div className="flex flex-wrap gap-2">
        {explainable ? (
          <Button size="sm" variant="ghost" className="w-fit" onClick={() => onExplain(message.id)}>
            Why this answer?
          </Button>
        ) : null}
        {onRegenerate ? (
          <Button size="sm" variant="outline" className="w-fit" onClick={onRegenerate}>
            Regenerate
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function AnswerBody({ message, onOpen }: { message: ChatMessage; onOpen: Open }) {
  if (message.status === "redacted") {
    return <p className="text-sm text-muted-foreground">{message.content}</p>;
  }
  if (message.status === "abstained") return <Abstained reason={message.reason_code} />;
  if (message.status === "error") {
    return <p role="alert" className="text-sm text-destructive">The answer couldn&apos;t be completed. Try asking again.</p>;
  }
  const citations: Cited[] = message.citations.map((c) => ({
    claim: c.claim_index,
    ref: c.evidence_ref,
    kind: c.evidence_kind as Kind,
    infoType: c.info_type,
    markers: c.markers,
  }));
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
            />
            <ClaimLabels cited={citations.filter((c) => c.claim === index)} />{" "}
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

function Thread({
  sessionId,
  live,
  onOpen,
  onExplain,
  onRegenerate,
}: {
  sessionId: string | null;
  live: Live | null;
  onOpen: Open;
  onExplain: Explain;
  onRegenerate: ((messageId: string) => void) | null;
}) {
  const messages = useQuery({
    queryKey: queryKeys.chatMessages(sessionId ?? "none"),
    queryFn: () =>
      unwrap(api().GET("/api/v1/chat/sessions/{chat_session_id}/messages", { params: { path: { chat_session_id: sessionId! } } })),
    enabled: sessionId !== null,
  });
  // Only the latest answer can be regenerated; earlier answers stay as they were.
  const last = messages.data?.at(-1);
  const regenerable = last && last.role === "assistant" && last.status !== "redacted" ? last.id : null;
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
              <Answer
                message={message}
                onOpen={onOpen}
                onExplain={onExplain}
                onRegenerate={onRegenerate && message.id === regenerable && !live ? () => onRegenerate(message.id) : undefined}
              />
            </div>
          )}
        </div>
      ))}
      {live ? (
        <div className="flex flex-col gap-3">
          {live.regenerating ? null : (
            <div className="flex flex-col items-end gap-1">
              <span className="text-xs font-medium text-muted-foreground">You</span>
              <p className="max-w-[80%] rounded-md bg-muted px-3 py-2 text-sm">{live.question}</p>
            </div>
          )}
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

/** The open conversation's name, with rename and delete (REQ-4.9-01). */
function ConversationBar({ session, onDeleted }: { session: Session; onDeleted: () => void }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(session.title);
  const [confirming, setConfirming] = useState(false);
  const rename = useMutation({
    mutationFn: (next: string) =>
      unwrap(
        api().PATCH("/api/v1/chat/sessions/{chat_session_id}", {
          params: { path: { chat_session_id: session.id } },
          body: { title: next },
        }),
      ),
    onSuccess: async () => {
      setEditing(false);
      await queryClient.invalidateQueries({ queryKey: queryKeys.chatSessions });
    },
  });
  const remove = useMutation({
    mutationFn: () =>
      unwrap(api().DELETE("/api/v1/chat/sessions/{chat_session_id}", { params: { path: { chat_session_id: session.id } } })),
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: queryKeys.chatMessages(session.id) });
      onDeleted();
      await queryClient.invalidateQueries({ queryKey: queryKeys.chatSessions });
    },
  });
  return (
    <div className="flex flex-wrap items-center gap-2">
      {editing ? (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const next = title.trim();
            if (next) rename.mutate(next);
          }}
        >
          <Label htmlFor="conversation-name" className="sr-only">
            Conversation name
          </Label>
          <Input
            id="conversation-name"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={200}
            autoFocus
            className="w-64"
          />
          <Button type="submit" size="sm" disabled={rename.isPending || !title.trim()}>
            Save
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => {
              setTitle(session.title);
              setEditing(false);
            }}
          >
            Cancel
          </Button>
        </form>
      ) : (
        <>
          <h2 className="text-base font-medium">{session.title}</h2>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setTitle(session.title);
              setEditing(true);
            }}
          >
            Rename
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>
            Delete
          </Button>
        </>
      )}
      {rename.isError ? <span role="alert" className="text-sm text-destructive">{describeError(rename.error)}</span> : null}
      {remove.isError ? <span role="alert" className="text-sm text-destructive">{describeError(remove.error)}</span> : null}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete “{session.title}”?</AlertDialogTitle>
          <AlertDialogDescription>
            Its questions, answers and your feedback on them are deleted, and this can&apos;t be undone. Your
            documents, calendar and memory are not affected.
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep</AlertDialogCancel>
            <AlertDialogAction destructive onClick={() => remove.mutate()}>
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

export function ChatView() {
  const queryClient = useQueryClient();
  const sessions = useQuery({ queryKey: queryKeys.chatSessions, queryFn: () => unwrap(api().GET("/api/v1/chat/sessions")) });
  const [selected, setSelected] = useState<string | null>(null);
  // Home's Ask bar and the command palette open Chat with ?q=: the question waits in the
  // composer; nothing is sent until the user presses Send.
  const params = useSearchParams();
  const [draft, setDraft] = useState(() => params?.get("q") ?? "");
  const [live, setLive] = useState<Live | null>(null);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const [explained, setExplained] = useState<string | null>(null);
  const current = sessions.data?.find((s) => s.id === selected) ?? sessions.data?.at(-1) ?? null;
  const sessionId = current?.id ?? null;

  function onEvent(event: StreamEvent) {
    setLive((state) => {
      if (!state) return state;
      switch (event.event) {
        case "run.status":
          return { ...state, stage: event.stage };
        case "answer.delta":
          return { ...state, claims: [...state.claims, event.text.trim()] };
        case "answer.citation":
          return { ...state, citations: [...state.citations, { claim: event.claim_index, ref: event.evidence_id }] };
        case "answer.abstained":
          return { ...state, abstained: event.reason_code };
        case "run.error":
          return { ...state, error: "The answer couldn't be completed. Try again." };
        default:
          return state;
      }
    });
  }

  async function run(question: string, regenerating: boolean, start: () => Promise<string>) {
    setBusy(true);
    setLive({ question, regenerating, stage: null, claims: [], citations: [], abstained: null, error: null });
    try {
      const id = await start();
      await queryClient.invalidateQueries({ queryKey: queryKeys.chatMessages(id) });
      setLive(null);
    } catch (error) {
      setLive((state) => (state ? { ...state, error: describeError(error) } : state));
    } finally {
      setBusy(false);
    }
  }

  function ask(question: string) {
    return run(question, false, async () => {
      let id = sessionId;
      if (!id) {
        const created = await unwrap(api().POST("/api/v1/chat/sessions", { body: { title: question.slice(0, 80) } }));
        id = created.id;
        setSelected(id);
        await queryClient.invalidateQueries({ queryKey: queryKeys.chatSessions });
      }
      await askStream(id, question, onEvent);
      return id;
    });
  }

  function regenerate(messageId: string) {
    const id = sessionId!;
    return run("", true, async () => {
      await regenerateStream(messageId, onEvent);
      return id;
    });
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-h1">Chat</h1>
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
      <section aria-label="Conversation" className="flex min-h-48 flex-col gap-4 rounded-md border p-4">
        {current ? <ConversationBar key={current.id} session={current} onDeleted={() => setSelected(null)} /> : null}
        {sessionId === null && !live ? (
          <p className="text-sm text-muted-foreground">No questions yet. Try “When is my next deadline?”</p>
        ) : (
          <Thread
            sessionId={sessionId}
            live={live}
            onOpen={(ref, kind, label, messageId) => setTarget({ ref, kind, label, messageId })}
            onExplain={setExplained}
            onRegenerate={busy ? null : (messageId) => void regenerate(messageId)}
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
      <ExplanationPanel
        messageId={explained}
        onClose={() => setExplained(null)}
        onOpenEvidence={(evidence) => {
          setExplained(null);
          setTarget(evidence);
        }}
      />
      <EvidenceDrawer target={target} onClose={() => setTarget(null)} />
    </div>
  );
}
