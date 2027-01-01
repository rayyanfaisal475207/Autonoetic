"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  BookOpen,
  Check,
  Library,
  Loader2,
  MessagesSquare,
  Pencil,
  Plug,
  RefreshCw,
  Route,
  SendHorizontal,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { LogoMark } from "@/components/brand/logo";
import { EvidenceDrawer, type EvidenceTarget } from "@/components/chat/evidence-drawer";
import { ExplanationPanel } from "@/components/chat/explanation-panel";
import { UndoRating } from "@/components/feedback/undo-rating";
import { InfoTypeBadge, Markers } from "@/components/memory/info-type";
import { AbstainCard } from "@/components/memory-ui/abstain-card";
import { CitationChip } from "@/components/memory-ui/citation-chip";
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
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { api, type ChatMessage, describeError, type FeedbackOut, queryKeys, sendFeedback, unwrap } from "@/lib/api";
import { abstention, askStreamFrom, regenerateStream, slotWords, STAGE_TEXT, type Stage, type StreamEvent } from "@/lib/chat";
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
  /** The abstention's reason code and what the question asked that nothing states. */
  abstained: { reason: string; missing: string[] } | null;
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
            <CitationChip
              key={c.ref}
              label={n}
              sourceType={c.kind === "calendar_event" ? "calendar" : null}
              onClick={() => onOpen(c.ref, c.kind, `Citation ${n}`)}
              aria-label={`Citation ${n}${about ? ` (${about})` : ""}: open the evidence`}
              className="mx-0.5"
            />
          );
        })}
    </>
  );
}

/** Every citation of one answer, in the order they are numbered: the inspector steps through them. */
function citationTargets(message: ChatMessage): EvidenceTarget[] {
  const seen = new Map<string, EvidenceTarget>();
  for (const c of message.citations) {
    if (!seen.has(c.evidence_ref)) {
      seen.set(c.evidence_ref, {
        ref: c.evidence_ref,
        kind: c.evidence_kind as Kind,
        label: `Citation ${seen.size + 1}`,
        messageId: message.id,
      });
    }
  }
  return [...seen.values()];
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
      <div className="flex flex-wrap items-center gap-1 text-small text-muted-foreground">
        <p role="status" className="flex items-center gap-1">
          <Check aria-hidden className="size-4 text-state-current" />
          Thanks for the feedback.
        </p>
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
    <div className="flex flex-wrap items-center gap-1 text-small text-muted-foreground">
      {undone ? <p role="status" className="mr-1">{undone}</p> : null}
      <span id={`useful-${messageId}`} className="mr-0.5">Was this useful?</span>
      <Button size="sm" variant="ghost" aria-describedby={`useful-${messageId}`} onClick={() => useful.mutate("relevant")}>
        <ThumbsUp aria-hidden />
        Yes
      </Button>
      <Button size="sm" variant="ghost" aria-describedby={`useful-${messageId}`} onClick={() => useful.mutate("not_relevant")}>
        <ThumbsDown aria-hidden />
        No
      </Button>
      {useful.isError ? <span role="alert" className="text-destructive">{describeError(useful.error)}</span> : null}
    </div>
  );
}

function Abstained({ reason, missing }: { reason: string | null | undefined; missing?: readonly string[] | null }) {
  const view = abstention(reason);
  return (
    <AbstainCard
      title={view.text}
      missing={slotWords(missing)}
      actions={
        view.action ? (
          <>
            <Link href={view.action.href} className={buttonVariants({ variant: "outline", size: "sm" })}>
              <Upload aria-hidden />
              {view.action.label}
            </Link>
            {view.action.href === "/documents" ? (
              <Link href="/connections" className={buttonVariants({ variant: "ghost", size: "sm" })}>
                <Plug aria-hidden />
                Connect a source
              </Link>
            ) : null}
          </>
        ) : null
      }
    />
  );
}

type Open = (target: EvidenceTarget, siblings: EvidenceTarget[]) => void;
type Explain = (messageId: string) => void;

/** Missing access, stale, conflicting: under the answer and never collapsed (wireframe §5). */
function Disclosures({ codes }: { codes: string[] | undefined }) {
  if (!codes?.length) return null;
  return (
    <ul aria-label="About this answer" className="flex flex-col gap-1 rounded-lg bg-state-possible-soft px-3 py-2 text-small text-foreground">
      {codes.map((code) => (
        <li key={code} className="flex gap-2">
          <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-state-possible" />
          {disclosureText(code)}
        </li>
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
  const grounded = message.status !== "redacted" && message.status !== "abstained" && message.status !== "error";
  const targets = grounded ? citationTargets(message) : [];
  return (
    <div className="flex flex-col gap-3">
      {message.regenerated_from ? (
        <Badge className="w-fit">
          <RefreshCw aria-hidden />
          Regenerated answer
        </Badge>
      ) : null}
      <AnswerBody message={message} targets={targets} onOpen={onOpen} />
      <Disclosures codes={message.disclosures} />
      <div className="flex flex-wrap items-center gap-x-1 gap-y-2 border-t border-border/70 pt-2">
        {explainable ? (
          <Button size="sm" variant="ghost" className="w-fit" onClick={() => onExplain(message.id)}>
            <Route aria-hidden />
            Why this answer?
          </Button>
        ) : null}
        {targets.length ? (
          <Button size="sm" variant="ghost" className="w-fit" onClick={() => onOpen(targets[0]!, targets)}>
            <Library aria-hidden />
            Sources ({targets.length})
          </Button>
        ) : null}
        {onRegenerate ? (
          <Button size="sm" variant="ghost" className="w-fit" onClick={onRegenerate}>
            <RefreshCw aria-hidden />
            Regenerate
          </Button>
        ) : null}
        {grounded ? (
          <div className="ml-auto">
            <Feedback messageId={message.id} />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function AnswerBody({ message, targets, onOpen }: { message: ChatMessage; targets: EvidenceTarget[]; onOpen: Open }) {
  if (message.status === "redacted") {
    return <p className="text-sm text-muted-foreground italic">{message.content}</p>;
  }
  if (message.status === "abstained") return <Abstained reason={message.reason_code} missing={message.missing_slots} />;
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
      <p className="text-answer text-foreground">
        {claims.map((claim, index) => {
          const cited = citations.filter((c) => c.claim === index);
          // A hedged statement is never styled like a fact (wireframe rule 1).
          const hedged = cited.some((c) => c.markers?.includes("uncertain"));
          return (
            <span key={index}>
              <span className={hedged ? "underline decoration-state-possible decoration-dotted underline-offset-4" : undefined}>
                {claim}
              </span>
              <Chips
                claim={index}
                citations={citations}
                numbering={numbering}
                onOpen={(ref) => onOpen(targets.find((t) => t.ref === ref)!, targets)}
              />
              <ClaimLabels cited={cited} />{" "}
            </span>
          );
        })}
      </p>
      {message.grounding === "partial" ? (
        <p className="text-small text-muted-foreground">Some statements were left out because your sources didn&apos;t support them.</p>
      ) : null}
    </div>
  );
}

const STEPS: { stage: Stage; label: string }[] = [
  { stage: "retrieving", label: "Finding evidence" },
  { stage: "checking_evidence", label: "Checking claims" },
  { stage: "generating", label: "Writing" },
  { stage: "verifying", label: "Verifying" },
];

/** Where a streaming answer is, as steps: a wait reads as work, not as a stall (plan §7.3). The
 * words are in the status line below; this is the picture of it. */
function StageSteps({ stage }: { stage: Stage }) {
  const at = STEPS.findIndex((s) => s.stage === stage);
  return (
    <ol aria-hidden className="flex flex-wrap items-center gap-1.5 text-caption">
      {STEPS.map((step, index) => (
        <li key={step.stage} className="flex items-center gap-1.5">
          {index > 0 ? <span className="h-px w-4 bg-border" /> : null}
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5",
              index < at && "bg-state-current-soft text-state-current",
              index === at && "bg-primary-soft text-primary-soft-foreground",
              index > at && "text-muted-foreground",
            )}
          >
            {index < at ? <Check className="size-3" /> : null}
            {index === at ? <span className="size-1.5 animate-pulse rounded-full bg-primary" /> : null}
            {step.label}
          </span>
        </li>
      ))}
    </ol>
  );
}

function UserMessage({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-end gap-1">
      <span className="sr-only">You</span>
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary-soft px-4 py-2.5 text-sm whitespace-pre-wrap text-primary-soft-foreground">
        {children}
      </p>
    </div>
  );
}

function AssistantMessage({ children, ...props }: React.ComponentProps<"div">) {
  return (
    <div className="flex gap-3">
      <span aria-hidden className="mt-0.5 hidden size-8 shrink-0 items-center justify-center rounded-full border bg-card shadow-xs sm:flex">
        <LogoMark className="size-5 text-primary" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2" {...props}>
        <span className="text-caption font-medium text-muted-foreground">Autonoetic</span>
        {children}
      </div>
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
    <div className="flex flex-col gap-6">
      {messages.isPending && sessionId ? <Pending label="Loading the conversation" /> : null}
      {messages.isError ? <PanelError error={messages.error} onRetry={() => void messages.refetch()} title="The conversation couldn't load" /> : null}
      {(messages.data ?? []).map((message) =>
        message.role === "user" ? (
          <UserMessage key={message.id}>{message.content}</UserMessage>
        ) : (
          <AssistantMessage key={message.id}>
            <div className="rounded-xl border bg-card px-5 pt-4 pb-2 shadow-xs">
              <Answer
                message={message}
                onOpen={onOpen}
                onExplain={onExplain}
                onRegenerate={onRegenerate && message.id === regenerable && !live ? () => onRegenerate(message.id) : undefined}
              />
            </div>
          </AssistantMessage>
        ),
      )}
      {live ? (
        <>
          {live.regenerating ? null : <UserMessage>{live.question}</UserMessage>}
          <AssistantMessage aria-live="polite" aria-busy={!live.abstained && !live.error}>
            {live.error ? <p role="alert" className="text-sm text-destructive">{live.error}</p> : null}
            {live.abstained ? <Abstained reason={live.abstained.reason} missing={live.abstained.missing} /> : null}
            {!live.error && !live.abstained && live.stage ? <StageSteps stage={live.stage} /> : null}
            {live.claims.length ? (
              <p className="text-answer text-foreground">
                {live.claims.join(" ")}
                {!live.error && !live.abstained ? (
                  <span aria-hidden className="ml-0.5 inline-block h-4 w-0.5 animate-pulse rounded-full bg-primary align-middle" />
                ) : null}
              </p>
            ) : null}
            {!live.error && !live.abstained && live.stage ? (
              <p role="status" className="text-small text-muted-foreground">{STAGE_TEXT[live.stage]}</p>
            ) : null}
          </AssistantMessage>
        </>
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
    <div className="flex min-h-10 flex-wrap items-center gap-2 border-b pb-3">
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
            className="h-9 w-64"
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
          <MessagesSquare aria-hidden className="size-4 text-muted-foreground" />
          <h2 className="mr-auto min-w-0 truncate text-h3">{session.title}</h2>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setTitle(session.title);
              setEditing(true);
            }}
          >
            <Pencil aria-hidden />
            <span className="max-sm:sr-only">Rename</span>
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>
            <Trash2 aria-hidden />
            <span className="max-sm:sr-only">Delete</span>
          </Button>
        </>
      )}
      {rename.isError ? <span role="alert" className="text-sm text-destructive">{describeError(rename.error)}</span> : null}
      {remove.isError ? <span role="alert" className="text-sm text-destructive">{describeError(remove.error)}</span> : null}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogTitle>Delete “{session.title}”?</AlertDialogTitle>
          <AlertDialogDescription>
            Autonoetic deletes its questions, answers and your feedback on them. You can&apos;t undo this. Your
            documents, calendar and memory aren&apos;t affected. Its audit log keeps only IDs and hashes of what was deleted, no content.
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

/**
 * Which sources answer (REQ-4.9-02): every source chat may use unless the user picks some. A
 * source chat may not use is not offered; the server checks again either way.
 */
function SourceFilter({ chosen, onChange }: { chosen: string[]; onChange: (ids: string[]) => void }) {
  const sources = useQuery({ queryKey: queryKeys.sources, queryFn: () => unwrap(api().GET("/api/v1/sources")) });
  const usable = (sources.data ?? []).filter((s) => s.eligible.chat);
  if (usable.length < 2) return null;
  const names = usable.filter((s) => chosen.includes(s.id)).map((s) => s.display_name);
  return (
    <details className="px-2 text-small">
      <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
        Answer from: {names.length ? names.join(", ") : "all your sources"}
      </summary>
      <fieldset className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5">
        <legend className="sr-only">Sources to answer from</legend>
        {usable.map((s) => (
          <label key={s.id} className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={chosen.includes(s.id)}
              onChange={(e) => onChange(e.target.checked ? [...chosen, s.id] : chosen.filter((id) => id !== s.id))}
            />
            {s.display_name}
          </label>
        ))}
        {chosen.length ? (
          <button type="button" className="text-primary underline-offset-4 hover:underline" onClick={() => onChange([])}>
            All sources
          </button>
        ) : null}
      </fieldset>
    </details>
  );
}

/** Questions to start from: a click puts one in the composer, and nothing is sent until Send. */
const SUGGESTED = ["When is my next deadline?", "What's on my calendar this week?", "What did I agree to do?"];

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
  const [siblings, setSiblings] = useState<EvidenceTarget[]>([]);
  const [explained, setExplained] = useState<string | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  // Only these sources answer (REQ-4.9-02); none chosen: every source chat may use.
  const [sourceIds, setSourceIds] = useState<string[]>([]);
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
          return { ...state, abstained: { reason: event.reason_code, missing: event.missing_slots ?? [] } };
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
      await askStreamFrom(id, question, sourceIds, onEvent);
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
    <div className="mx-auto flex w-full max-w-[760px] flex-col gap-6">
      <PageHeader
        title="Chat"
        description="Ask about your documents and calendar. Every answer cites its evidence, or says what is missing."
      />
      {sessions.isError ? <PanelError error={sessions.error} onRetry={() => void sessions.refetch()} title="Conversations couldn't load" /> : null}
      {sessions.data && sessions.data.length > 1 ? (
        <nav aria-label="Conversations" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1">
          {sessions.data.map((s) => (
            <button
              key={s.id}
              type="button"
              aria-current={s.id === sessionId ? "page" : undefined}
              onClick={() => setSelected(s.id)}
              className={cn(
                "inline-flex h-8 max-w-56 shrink-0 items-center truncate rounded-full border px-3 text-small font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                s.id === sessionId
                  ? "border-primary/30 bg-primary-soft text-primary-soft-foreground"
                  : "bg-card text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <span className="truncate">{s.title}</span>
            </button>
          ))}
        </nav>
      ) : null}
      <section aria-label="Conversation" className="flex min-h-48 flex-col gap-6">
        {current ? <ConversationBar key={current.id} session={current} onDeleted={() => setSelected(null)} /> : null}
        {sessionId === null && !live ? (
          <div className="flex flex-col items-center gap-4 rounded-xl border border-dashed bg-surface-sunken/60 px-6 py-10 text-center">
            <span className="flex size-12 items-center justify-center rounded-full bg-primary-soft">
              <BookOpen aria-hidden className="size-6 text-primary" />
            </span>
            <p className="max-w-sm text-sm text-muted-foreground">No questions yet. Try “When is my next deadline?”</p>
            <ul aria-label="Suggested questions" className="flex flex-wrap justify-center gap-2">
              {SUGGESTED.map((question) => (
                <li key={question}>
                  <button
                    type="button"
                    onClick={() => {
                      setDraft(question);
                      composer.current?.focus();
                    }}
                    className="rounded-full border bg-card px-3 py-1.5 text-small text-foreground shadow-xs transition-colors hover:border-primary/40 hover:bg-primary-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    {question}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <Thread
            sessionId={sessionId}
            live={live}
            onOpen={(evidence, all) => {
              setSiblings(all);
              setTarget(evidence);
            }}
            onExplain={setExplained}
            onRegenerate={busy ? null : (messageId) => void regenerate(messageId)}
          />
        )}
      </section>
      <form
        className="sticky bottom-4 z-10 flex flex-col gap-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          const question = draft.trim();
          if (!question || busy) return;
          setDraft("");
          void ask(question);
        }}
      >
        <Label htmlFor="question" className="sr-only">
          Your question
        </Label>
        <div className="flex items-end gap-2 rounded-xl border bg-card p-2 shadow-md transition-shadow focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/25">
          <textarea
            id="question"
            ref={composer}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
            rows={1}
            maxLength={2000}
            placeholder="Ask about your documents and calendar…"
            aria-describedby="question-hint"
            className="max-h-48 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-answer [field-sizing:content] placeholder:text-muted-foreground focus-visible:outline-none"
          />
          <Button type="submit" disabled={busy || !draft.trim()}>
            {busy ? <Loader2 aria-hidden className="animate-spin" /> : <SendHorizontal aria-hidden />}
            {busy ? "Answering…" : "Send"}
          </Button>
        </div>
        <SourceFilter chosen={sourceIds} onChange={setSourceIds} />
        <p id="question-hint" className="hidden px-2 text-caption text-muted-foreground sm:block">
          <Kbd>Enter</Kbd> to send · <Kbd>Shift</Kbd> + <Kbd>Enter</Kbd> for a new line
        </p>
      </form>
      <ExplanationPanel
        messageId={explained}
        onClose={() => setExplained(null)}
        onOpenEvidence={(evidence) => {
          setExplained(null);
          setSiblings([]);
          setTarget(evidence);
        }}
      />
      <EvidenceDrawer target={target} siblings={siblings} onNavigate={setTarget} onClose={() => setTarget(null)} />
    </div>
  );
}
