/** Top-level sections of the app shell, with the epic that builds each screen. */
export interface Section {
  href: string;
  label: string;
  summary: string;
  epic: string;
  wireframe: string; // section of mvp1/docs/web/wireframes.md
  backend: "ready" | "planned";
  /** The screens are built (the overview says so instead of naming a future epic). */
  built?: boolean;
}

export const SECTIONS: readonly Section[] = [
  {
    href: "/chat",
    label: "Chat",
    summary: "Ask about your documents and calendar. Answers cite their evidence or say what is missing.",
    epic: "MVP1 6 and 8",
    wireframe: "§4 Chat with citations and abstention",
    backend: "ready",
    built: true,
  },
  {
    href: "/documents",
    label: "Documents",
    summary: "Upload PDF, DOCX and TXT files or EML emails, follow processing, replace versions and delete with verification.",
    epic: "MVP1 2 (screens)",
    wireframe: "§2 Upload and processing status",
    backend: "ready",
    built: true,
  },
  {
    href: "/memory",
    label: "Memory",
    summary: "What Autonoetic knows, how it knows it, its history, and how to correct or delete it.",
    epic: "MVP1 8",
    wireframe: "§6 Memory list and detail",
    backend: "ready",
    built: true,
  },
  {
    href: "/people",
    label: "People",
    summary: "The people your sources name, merged only on evidence, with a review for possible duplicates.",
    epic: "MVP2 1 (screens)",
    wireframe: "MVP 2: People and Identity review",
    backend: "ready",
    built: true,
  },
  {
    href: "/conflicts",
    label: "Conflicts",
    summary: "Where your sources disagree: every value with its source and reason, and your choice kept as a correction.",
    epic: "MVP2 7 (screens)",
    wireframe: "§12 Conflicts (ConflictCard)",
    backend: "ready",
    built: true,
  },
  {
    href: "/commitments",
    label: "Commitments",
    summary: "Promises in your sources, with owners you confirm. Nothing is assigned silently and no one else is contacted.",
    epic: "MVP2 7 (screens)",
    wireframe: "§13 Commitments",
    backend: "ready",
    built: true,
  },
  {
    href: "/briefs",
    label: "Briefs",
    summary: "Meeting briefs from your calendar and documents: what changed, open commitments and questions, each with its sources.",
    epic: "MVP2 8",
    wireframe: "§14 Brief and \"Prepare me\"",
    backend: "ready",
    built: true,
  },
  {
    href: "/suggestions",
    label: "Suggestions",
    summary: "At most one grounded suggestion per session, with why now, its evidence and your controls.",
    epic: "MVP1 10",
    wireframe: "§7 Suggestion card",
    backend: "ready",
    built: true,
  },
  {
    href: "/insights",
    label: "Insights",
    summary: "Every suggestion you were shown, with read state and snoozes by item, topic or kind.",
    epic: "MC5",
    wireframe: "§7a Insight feed and snoozes",
    backend: "ready",
    built: true,
  },
  {
    href: "/calendar",
    label: "Calendar",
    summary: "Connect Google Calendar read-only, choose calendars and see sync status.",
    epic: "MVP1 7 (screens)",
    wireframe: "§3 Calendar connection",
    backend: "ready",
    built: true,
  },
  {
    href: "/connections",
    label: "Connections",
    summary: "Pick Google Drive files and Gmail labels, follow their sync and stop or delete them.",
    epic: "MVP2 4 and MVP2 5 (screens)",
    wireframe: "§10 Connections: Google Drive and Gmail",
    backend: "ready",
    built: true,
  },
  {
    href: "/sources",
    label: "Sources",
    summary: "Every source, what each may be used for, and what is actually eligible.",
    epic: "MVP1 1 (screens)",
    wireframe: "§1c Sources",
    backend: "ready",
    built: true,
  },
  {
    href: "/settings",
    label: "Settings",
    summary: "Profile, sessions, consents and verified deletions.",
    epic: "MVP1 1 (screens)",
    wireframe: "§8 Settings and privacy",
    backend: "ready",
    built: true,
  },
];

/** Shown only to internal evaluators (``roles`` on /me); the API enforces it either way. */
export const EVALUATION_SECTION: Section = {
  href: "/evaluation",
  label: "Evaluation",
  summary: "Internal: recorded evaluation runs on synthetic worlds, with targets and cases.",
  epic: "MVP1 11",
  wireframe: "§9 Evaluation view",
  backend: "ready",
  built: true,
};

export function sectionFor(href: string): Section {
  const section = SECTIONS.find((s) => s.href === href);
  if (!section) throw new Error(`unknown section ${href}`);
  return section;
}
