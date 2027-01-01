/** The sidebar's groups, in order (redesign plan §6). Settings and Evaluation sit at the bottom. */
export type SectionGroup = "ask" | "know" | "review" | "prepare" | "sources" | "account";

export const GROUP_LABELS: Record<SectionGroup, string> = {
  ask: "Ask",
  know: "Know",
  review: "Review",
  prepare: "Prepare",
  sources: "Sources",
  account: "Account",
};

/** Top-level sections of the app shell. */
export interface Section {
  href: string;
  label: string;
  group: SectionGroup;
  summary: string;
  backend: "ready" | "planned";
  /** The screens are built (the overview says so instead of naming a future epic). */
  built?: boolean;
}

export const SECTIONS: readonly Section[] = [
  {
    href: "/chat",
    label: "Chat",
    group: "ask",
    summary: "Ask about your documents and calendar. Answers cite their evidence or say what is missing.",
    backend: "ready",
    built: true,
  },
  {
    href: "/documents",
    label: "Documents",
    group: "sources",
    summary: "Upload PDF, DOCX and TXT files or EML emails, follow processing, replace versions and delete with verification.",
    backend: "ready",
    built: true,
  },
  {
    href: "/memory",
    label: "Memory",
    group: "know",
    summary: "What Autonoetic knows, how it knows it, its history, and how to correct or delete it.",
    backend: "ready",
    built: true,
  },
  {
    href: "/people",
    label: "People",
    group: "know",
    summary: "The people your sources name, merged only on evidence, with a review for possible duplicates.",
    backend: "ready",
    built: true,
  },
  {
    href: "/conflicts",
    label: "Conflicts",
    group: "review",
    summary: "Where your sources disagree: every value with its source and reason, and your choice kept as a correction.",
    backend: "ready",
    built: true,
  },
  {
    href: "/commitments",
    label: "Commitments",
    group: "review",
    summary: "Promises in your sources, with owners you confirm. Nothing is assigned silently and no one else is contacted.",
    backend: "ready",
    built: true,
  },
  {
    href: "/briefing",
    label: "Daily briefing",
    group: "prepare",
    summary: "Your day at your briefing time or on demand: schedule, priorities, deadlines, commitments and conflicts, each cited.",
    backend: "ready",
    built: true,
  },
  {
    href: "/briefs",
    label: "Briefs",
    group: "prepare",
    summary: "Meeting briefs from your calendar and documents: what changed, open commitments and questions, each with its sources.",
    backend: "ready",
    built: true,
  },
  {
    href: "/suggestions",
    label: "Suggestions",
    group: "review",
    summary: "At most one grounded suggestion per session, with why now, its evidence and your controls.",
    backend: "ready",
    built: true,
  },
  {
    href: "/insights",
    label: "Insights",
    group: "review",
    summary: "Every suggestion you were shown, with why now, your controls, what is coming up and snoozes.",
    backend: "ready",
    built: true,
  },
  {
    href: "/goals",
    label: "Goals",
    group: "prepare",
    summary: "What you are working towards: goals you confirm, their milestones, history and check-ins.",
    backend: "ready",
    built: true,
  },
  {
    href: "/plans",
    label: "Plans",
    group: "prepare",
    summary: "Plan my week: proposed sessions with their reasons and evidence, to accept, edit or reject.",
    backend: "ready",
    built: true,
  },
  {
    href: "/observations",
    label: "Observations",
    group: "know",
    summary: "Patterns noticed in your connected sources, with how sure each is, to correct, stop or delete.",
    backend: "ready",
    built: true,
  },
  {
    href: "/calendar",
    label: "Calendar",
    group: "sources",
    summary: "Connect Google Calendar read-only, choose calendars and see sync status.",
    backend: "ready",
    built: true,
  },
  {
    href: "/connections",
    label: "Connections",
    group: "sources",
    summary: "Pick Google Drive files and Gmail labels, follow their sync and stop or delete them.",
    backend: "ready",
    built: true,
  },
  {
    href: "/sources",
    label: "Sources",
    group: "sources",
    summary: "Every source, what each may be used for, and what is actually eligible.",
    backend: "ready",
    built: true,
  },
  {
    href: "/settings",
    label: "Settings",
  group: "account",
    summary: "Profile, sessions, consents and verified deletions.",
    backend: "ready",
    built: true,
  },
];

/** Shown only to internal evaluators (``roles`` on /me); the API enforces it either way. */
export const EVALUATION_SECTION: Section = {
  href: "/evaluation",
  label: "Evaluation",
  group: "account",
  summary: "Internal: recorded evaluation runs on synthetic worlds, with targets and cases.",
  backend: "ready",
  built: true,
};

export function sectionFor(href: string): Section {
  const section = SECTIONS.find((s) => s.href === href);
  if (!section) throw new Error(`unknown section ${href}`);
  return section;
}

/** One sidebar entry: a section, or a page inside one (Identity review lives under People). */
export interface NavItem {
  href: string;
  label: string;
  group: SectionGroup;
}

export const IDENTITY_REVIEW: NavItem = { href: "/people/review", label: "Identity review", group: "review" };

/** The sidebar's order within each group (plan §6). Routes and labels are the sections' own. */
const NAV_ORDER = [
  "/chat",
  "/memory",
  "/people",
  "/observations",
  "/conflicts",
  "/commitments",
  "/people/review",
  "/suggestions",
  "/briefing",
  "/insights",
  "/briefs",
  "/goals",
  "/plans",
  "/documents",
  "/connections",
  "/calendar",
  "/sources",
  "/settings",
  "/evaluation",
];

export function navItems(sections: readonly Section[]): NavItem[] {
  const items: NavItem[] = [...sections, IDENTITY_REVIEW];
  return items.sort((a, b) => NAV_ORDER.indexOf(a.href) - NAV_ORDER.indexOf(b.href));
}

/** The entry a path belongs to: the longest href that is the path or a parent of it. */
export function currentHref(pathname: string, items: readonly { href: string }[]): string | null {
  let best: string | null = null;
  for (const { href } of items) {
    if ((pathname === href || pathname.startsWith(`${href}/`)) && (!best || href.length > best.length)) best = href;
  }
  return best;
}
