import {
  CalendarDays,
  Contact,
  FileText,
  FolderGit2,
  HardDrive,
  ListChecks,
  Mail,
  MessageSquare,
  PenLine,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";

/** The kinds of source the design distinguishes (plan §4.1; Google Tasks, MVP3 M3-02;
 * Google Contacts, M3-03; a GitHub repository, M3-04), plus a correction by you. */
export type SourceKind =
  | "document"
  | "email"
  | "drive"
  | "calendar"
  | "task"
  | "contact"
  | "repository"
  | "chat"
  | "correction";

const KIND_OF: Record<string, SourceKind> = {
  upload: "document",
  document: "document",
  documents: "document",
  extraction: "document",
  chunk: "document",
  pdf: "document",
  docx: "document",
  txt: "document",
  gmail: "email",
  eml: "email",
  email: "email",
  drive: "drive",
  google_drive: "drive",
  calendar: "calendar",
  gcal_calendar: "calendar",
  calendar_event: "calendar",
  google_calendar: "calendar",
  task: "task",
  tasks: "task",
  gtasks_list: "task",
  google_tasks: "task",
  github_repo: "repository",
  github: "repository",
  issue: "repository",
  pull_request: "repository",
  commit: "repository",
  release: "repository",
  chat: "chat",
  user: "correction",
  user_correction: "correction",
  correction: "correction",
};

/** Raw source types from the API ("gmail", "upload", "gcal_calendar" …) to a display kind. */
export function sourceKind(raw: string | null | undefined): SourceKind {
  return (raw && KIND_OF[raw.toLowerCase()]) || "document";
}

export const SOURCE_META: Record<SourceKind, { icon: LucideIcon; label: string; tint: string; edge: string }> = {
  document: { icon: FileText, label: "Document", tint: "text-source-document", edge: "border-source-document/35" },
  email: { icon: Mail, label: "Email", tint: "text-source-email", edge: "border-source-email/35" },
  drive: { icon: HardDrive, label: "Drive file", tint: "text-source-drive", edge: "border-source-drive/40" },
  calendar: { icon: CalendarDays, label: "Calendar event", tint: "text-source-calendar", edge: "border-source-calendar/35" },
  task: { icon: ListChecks, label: "Task", tint: "text-source-task", edge: "border-source-task/35" },
  contact: { icon: Contact, label: "Contact", tint: "text-source-contact", edge: "border-source-contact/35" },
  repository: { icon: FolderGit2, label: "GitHub record", tint: "text-source-repository", edge: "border-source-repository/35" },
  chat: { icon: MessageSquare, label: "Your chat", tint: "text-source-chat", edge: "border-source-chat/35" },
  correction: { icon: PenLine, label: "Your correction", tint: "text-source-chat", edge: "border-source-chat/35" },
};

/** The source-type icon in its tint. Always decorative: the source is named in text nearby. */
export function SourceIcon({ type, kind, className }: { type?: string | null; kind?: SourceKind; className?: string }) {
  const meta = SOURCE_META[kind ?? sourceKind(type)];
  const Icon = meta.icon;
  return <Icon aria-hidden strokeWidth={1.75} className={cn("size-4 shrink-0", meta.tint, className)} />;
}

/** Icon tile used in evidence headers. */
export function SourceTile({ type, kind, className }: { type?: string | null; kind?: SourceKind; className?: string }) {
  return (
    <span className={cn("inline-flex size-8 shrink-0 items-center justify-center rounded-md border bg-card", className)}>
      <SourceIcon type={type} kind={kind} />
    </span>
  );
}

/** Icon plus a word: "Email", "Drive file" … (or the given label). */
export function SourceBadge({
  type,
  kind,
  label,
  className,
}: {
  type?: string | null;
  kind?: SourceKind;
  label?: string;
  className?: string;
}) {
  const resolved = kind ?? sourceKind(type);
  const meta = SOURCE_META[resolved];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-sm border bg-card px-1.5 py-0.5 text-caption font-medium text-foreground",
        meta.edge,
        className,
      )}
    >
      <SourceIcon kind={resolved} className="size-3.5" />
      {label ?? meta.label}
    </span>
  );
}
