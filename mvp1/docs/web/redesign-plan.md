# Autonoetic web redesign plan

| | |
|---|---|
| Status | Plan, 2026-12-15. To be followed by the redesign work on branch `mvp2/ui-redesign`. |
| Owner | Zarsham Waleed |
| Scope | `mvp1/apps/web`: every screen of MVP 1 and MVP 2 (22 pages, 77 components) |
| Keeps | Every route, feature, API call, test assertion and wireframe rule in [wireframes.md](wireframes.md) |
| First deadline | Pre-defense, Thursday 2026-12-17: the demo path complete (§10, phases 0–4); freeze Wednesday 2026-12-16 20:00 PKT |

---

## 1. Why redesign

The app works and is accessible, but it looks like a scaffold:
- neutral grey shadcn defaults, no brand colour and no typography of its own;
- a top bar with 13 links in one row, so nothing tells the user where to start;
- each page is a plain list, so the product's strongest ideas are invisible: evidence behind every answer, values that change over time, and sources that can disagree.

The redesign makes those ideas visible and makes the app feel like a calm, trustworthy, premium product. It changes how things look and flow. It does not change what the app does.

## 2. Design concept: "Evidence, in time"

*Autonoetic* is Tulving's word for the memory that knows itself across time: remembering not only *what* is true, but *when* it was true and *how* you know it. The product is that idea built as software: a personal world model where every answer carries its evidence and every fact carries its history.

The design follows from it:

| Idea in the product | How the design shows it |
|---|---|
| **Evidence**: nothing is asserted without a source | Citation chips on every claim; source text set in a serif, like a quotation; one evidence drawer everywhere |
| **Time**: values change, and earlier ones stay in the history | A *time rail* (a vertical history) on facts, people and briefs; earlier values are visibly "earlier", never styled as current |
| **Certainty**: grounded, hedged or unknown | A small, fixed set of state colours and badges; abstentions look deliberate, not like errors |
| **The self at the centre** | The logo: a point (the self) with an orbit arc (time) around it |
| **Control and consent** | What is used, blocked or excluded is always shown in plain words, never hidden |

**Feel:** calm, precise, quietly premium. Think of a well-made research instrument or a good notebook, not a flashy dashboard. Lots of whitespace, one strong accent colour, and soft depth instead of heavy borders.

### Principles (in priority order)

1. **Evidence is the hero.** Sources are visible, tangible and one click away. Text that isn't grounded is never styled as a fact (wireframes rule 1).
2. **Time is a first-class dimension.** Every value says whether it is current, and its history is a click away.
3. **Calm by default, rich on demand.** Show the answer first; open the Why, evidence and history in drawers and panels.
4. **Every state is designed.** Loading, empty, error with Retry, offline, abstained, uncertain (wireframes rule 2).
5. **The user stays in control.** Permissions and eligibility are displayed, never decided, in the browser (wireframes rule 3).
6. **Accessible by construction.** WCAG 2.2 AA, keyboard first, axe clean (wireframes rule 6).

## 3. Brand

### 3.1 Logo
- **Mark:** a filled circle (the self) with an open orbit arc around it, about 300°, its gap at the upper right, plus a small dot on the arc (a remembered moment). Drawn as an inline SVG React component (`components/brand/logo.tsx`), in `currentColor`, so it works on any background and in both themes.
- **Wordmark:** "Autonoetic" in the display serif (§4.2), weight 600, slight negative tracking.
- **Uses:** mark plus wordmark in the sidebar and on the sign-in page; the mark alone in the collapsed sidebar and as the favicon (`app/icon.svg`).

### 3.2 Voice
- Plain, calm and exact. Short sentences, no exclamation marks, no hype.
- The app says what it knows and how: "From *Project plan v3*, page 2". When it doesn't know, it says so and what is missing: "Your sources don't say when the pilot starts. Missing: a document or event that gives the date."
- Buttons are verbs: *Ask*, *Prepare me*, *Confirm owner*, *Keep separate*, *Stop and exclude*.

## 4. Design system

All values are CSS variables in `src/app/globals.css`, exposed to Tailwind v4 through `@theme inline`. They replace the neutral shadcn set. The existing variable names (`--primary`, `--muted`, `--border` and so on) are kept, so every existing component picks up the new look at once. New names are added for what the product needs.

### 4.1 Colour (OKLCH)

**Neutrals: "ink"**, a cool, slightly blue-violet grey (hue 265):

| Token | Light | Dark | Use |
|---|---|---|---|
| `--background` | `oklch(0.985 0.004 265)` | `oklch(0.16 0.016 270)` | App background |
| `--card` / `--surface` | `oklch(1 0 0)` | `oklch(0.205 0.018 270)` | Cards, panels, drawers |
| `--surface-sunken` / `--muted` | `oklch(0.965 0.006 265)` | `oklch(0.24 0.018 270)` | Sidebar, table headers, wells |
| `--foreground` | `oklch(0.21 0.025 265)` | `oklch(0.96 0.006 265)` | Body text |
| `--muted-foreground` | `oklch(0.48 0.02 265)` | `oklch(0.74 0.015 265)` | Secondary text (≥ 4.5:1 on card and background) |
| `--border` | `oklch(0.915 0.008 265)` | `oklch(1 0 0 / 10%)` | Hairlines |
| `--input` | `oklch(0.87 0.01 265)` | `oklch(1 0 0 / 16%)` | Input borders |

**Brand: "Recall indigo"**, the one strong accent:

| Token | Light | Dark |
|---|---|---|
| `--primary` | `oklch(0.50 0.19 275)` | `oklch(0.72 0.15 275)` |
| `--primary-foreground` | `oklch(0.99 0 0)` | `oklch(0.18 0.03 275)` |
| `--primary-soft` (tints, selected nav) | `oklch(0.955 0.03 275)` | `oklch(0.30 0.07 275)` |
| `--ring` | `oklch(0.55 0.17 275)` | `oklch(0.72 0.15 275)` |
| `--brand-gradient` | `linear-gradient(135deg, oklch(0.30 0.11 285), oklch(0.46 0.17 268))` | same |

**Evidence: "source teal"**, used only for citations and evidence, so the eye learns that teal means "this comes from a source":

| Token | Light | Dark |
|---|---|---|
| `--evidence` | `oklch(0.50 0.09 195)` | `oklch(0.78 0.09 195)` |
| `--evidence-soft` | `oklch(0.955 0.025 195)` | `oklch(0.28 0.04 195)` |
| `--highlight` (quoted span) | `oklch(0.93 0.07 95)` | `oklch(0.40 0.07 95)` |

**Memory states.** These are fixed, and always shown with an icon and a word, never colour alone:

| State | Token | Light text / soft background | Icon (lucide) | Badge text |
|---|---|---|---|---|
| Current | `--state-current` | `oklch(0.50 0.13 155)` / `oklch(0.96 0.04 155)` | `CircleCheck` | Current |
| Earlier (superseded) | `--state-earlier` | `oklch(0.50 0.02 265)` / `oklch(0.95 0.005 265)` | `History` | Earlier · until 14 Mar |
| Possible (hedged, uncertain owner) | `--state-possible` | `oklch(0.52 0.12 70)` / `oklch(0.96 0.05 85)` | `CircleHelp` | Possible / Owner unclear |
| Conflicting | `--state-conflict` | `oklch(0.52 0.19 25)` / `oklch(0.96 0.03 25)` | `GitCompareArrows` | Sources disagree |
| Excluded / blocked | `--state-excluded` | `oklch(0.45 0.02 265)` / `oklch(0.95 0.005 265)` | `Lock` | Not used: reason |
| Former (relationship) | `--state-earlier` | as Earlier | `History` | Former |

`--destructive` = `--state-conflict`, and `--warning` = `--state-possible`. Dark values: the same hues at L 0.78 for text and L 0.30 for soft backgrounds.

**Source types.** An icon is always present; colour only tints the icon and chip edge:

| Source | Hue | Icon |
|---|---|---|
| Document (PDF, DOCX, TXT) | 285 violet | `FileText` |
| Email (Gmail, .eml) | 15 rose | `Mail` |
| Drive file | 80 amber | `HardDrive` |
| Calendar event | 230 sky | `CalendarDays` |
| Your chat or correction | 265 ink | `MessageSquare` / `PenLine` |

**Contrast:** every text pair is checked at ≥ 4.5:1 (≥ 3:1 for large text and icons) in both themes with a small script (`scripts/check-contrast.mjs`) before Phase 1 is committed. The axe suite remains the gate.

### 4.2 Typography

Fonts are self-hosted with `next/font`, because the CSP allows `font-src 'self'` only. No CDN.

| Role | Family | Where |
|---|---|---|
| UI sans | **Inter** (variable, `font-feature-settings: "cv11", "ss01"`) | Everything by default |
| Display and evidence serif | **Source Serif 4** (variable) | Page titles (H1), the wordmark, the sign-in hero, and **quoted source text** (evidence spans, brief quotes) |
| Mono | **JetBrains Mono** | IDs, hashes, keyboard hints, the evaluation tables |

The serif is reserved for page titles and source quotes, so the user feels the difference between the app speaking and a source speaking.

**Scale** (rem at a 16 px root; the app body is 14 px, chat answers 15–16 px):

| Token | Size / line | Weight | Use |
|---|---|---|---|
| `text-display` | 36 / 40 | serif 600 | Sign-in hero, Home greeting |
| `text-h1` | 28 / 34 | serif 600 | Page titles |
| `text-h2` | 20 / 28 | sans 600 | Section titles |
| `text-h3` | 16 / 24 | sans 600 | Card titles |
| `text-body` | 14 / 22 | sans 400 | Default |
| `text-answer` | 15.5 / 26 | sans 400 | Chat answers, brief body |
| `text-small` | 13 / 20 | sans 400–500 | Meta, tables |
| `text-caption` | 12 / 16 | sans 500, tracking +0.01em | Badges, labels, timestamps |

Tabular numbers (`tabular-nums`) are used in tables, counts and dates.

### 4.3 Space, size, radius, depth, motion
- **Spacing:** a 4 px grid. Page padding 24 px (desktop) / 16 px (mobile). Card padding 20 px. Gaps between sections 32 px.
- **Content widths:** reading column 720 px (chat, brief, fact detail); app content up to 1200 px; the sidebar 256 px, collapsed 64 px.
- **Radius:** `--radius` 0.75rem. sm 6 px (badges, chips), md 10 px (inputs, buttons), lg 14 px (cards), xl 20 px (dialogs, hero panels), full (avatars, pills).
- **Elevation:** shadows instead of heavy borders. Cards get a hairline border plus `shadow-xs`; raised elements get layered soft shadows tinted with ink:
  - `--shadow-xs: 0 1px 2px oklch(0.21 0.025 265 / 6%)`
  - `--shadow-sm: 0 1px 3px … / 8%, 0 1px 2px … / 4%`
  - `--shadow-md: 0 4px 12px … / 8%, 0 2px 4px … / 4%` (popovers, drawers)
  - `--shadow-lg: 0 12px 32px … / 12%` (dialogs)

  In dark mode, shadows are replaced by a 1 px lighter top border and a surface step.
- **Motion:** 150 ms (hover, press), 200 ms (popovers, tabs), 250 ms (drawers, dialogs), with `cubic-bezier(0.2, 0.8, 0.2, 1)`. Fade plus a 4–8 px slide only. Skeletons shimmer slowly (1.6 s). Everything respects `prefers-reduced-motion` (no slide, no shimmer).
- **Focus:** a 2 px `--ring` outline with a 2 px offset on every interactive element. Never removed.

### 4.4 Themes
- **Light is the hero theme**, the one shown in the demo. **Dark** is fully supported through the same tokens.
- Theme selection: follow the system by default. A *Light / Dark / System* switch lives in Settings → Appearance and the account menu. It's stored in `localStorage` and applied as `data-theme` on `<html>` by a tiny script carrying the CSP nonce, so there is no flash.
- If the nonce script isn't ready by the freeze, ship "follow the system" only, as the app does today.

### 4.5 Iconography and illustration
- Icons: **lucide-react**, stroke 1.75, at 16 px in text and 20 px in the navigation, always `aria-hidden` next to a visible or screen-reader label.
- Empty-state illustrations: small inline SVGs built from the logo's orbit motif (a dot, arcs and dashed paths) in `--primary-soft` and `--evidence-soft`. One per empty state type (no documents, no memory yet, nothing to review, no briefs, no connections). No external images (CSP `img-src 'self' blob: data:`).

## 5. Components

### 5.1 Base components (`src/components/ui/`)

These are shadcn-style, built on Radix with CVA variants and the tokens above. Existing: `button`, `input`, `label`, `card`, `badge`, `alert`, `alert-dialog`. To restyle or add:

| Component | Notes | New dependency |
|---|---|---|
| Button | Variants: primary, secondary, outline, ghost, destructive, link. Sizes sm, md, lg, icon. A loading state with a spinner that keeps the width | — |
| Input, Textarea, Select, Checkbox, Switch, RadioGroup | 40 px height, hint and error text, `aria-describedby` | `@radix-ui/react-select`, `-checkbox`, `-switch`, `-radio-group` |
| Card | Header (title, description, action), body, footer; `interactive` variant with a hover lift | — |
| Badge, StatusPill | Neutral, primary and evidence; the state variants from §4.1 | — |
| Tabs | Underline style for pages, pill style inside cards | `@radix-ui/react-tabs` |
| Dialog, Sheet (side drawer) | Sheet for the evidence inspector and the Why panel on narrow screens | `@radix-ui/react-dialog` |
| DropdownMenu, Popover, Tooltip | Account menu, row actions, citation previews | `@radix-ui/react-dropdown-menu`, `-popover`, `-tooltip` |
| Toast | Success and undo toasts ("Rating removed. Undo") | `sonner` (small, accessible) |
| Table | Sticky header, row hover, sortable header button, a density toggle | — |
| Skeleton | Shapes that match the content they replace | — |
| Avatar | Initials on a hue derived from the name (deterministic), for people | `@radix-ui/react-avatar` |
| Separator, ScrollArea, Kbd | — | `@radix-ui/react-separator`, `-scroll-area` |
| EmptyState, ErrorState, OfflineState | Illustration, title, one sentence, one action. ErrorState always has *Retry*. Replaces `panel-state.tsx` and `section-placeholder.tsx` visually, keeping their roles and texts | — |
| PageHeader | Breadcrumb, serif H1, one-line description, actions on the right | — |
| StatTile | Label, value, delta or target, optional sparkline (evaluation and home) | — |

Every added package is a Radix primitive or `sonner`. Nothing else is added without a reason written in the commit.

### 5.2 Signature components (`src/components/memory-ui/`)

These carry the concept. Build them once and use them everywhere:

1. **CitationChip:** a small rounded chip `[1]` in `--evidence`, with the source-type icon. Hovering (or focusing) shows a tooltip with the source title, date and the first 140 characters of the span. Clicking opens the evidence drawer. Keyboard: Enter opens it.
2. **EvidenceQuote:** a source header (icon, title, type, date, location such as page 2 or "Thread: Budget, message 3"), then the quoted text in the serif with the span highlighted (`--highlight`), and an *Open source* link. Used in the drawer, fact detail, conflicts and briefs.
3. **EvidenceDrawer:** a right-hand sheet, 480 px, listing every EvidenceQuote for a claim. It keeps the existing evidence-inspector behaviour (revalidated spans, deleted evidence shown as deleted).
4. **StateBadge:** the memory states from §4.1. One component, so the vocabulary never drifts.
5. **TimeRail:** a vertical line with dated nodes. The current value is a filled primary node; earlier values are hollow, muted nodes with "until <date>"; each node holds its value, state, source chip and who changed it (source, your correction, undo). Used in fact detail, person relationships and the brief's "What changed".
6. **ChangeDiff:** `earlier value → current value`. The earlier value is muted with a `History` icon (never struck through, never styled as current), and the current value is in full colour. Both have citations.
7. **TrustMeter:** 3 segments (low, medium, high) with a label, showing explanation trust from MVP2 10, plus a tooltip that explains what it is based on.
8. **WhyPanel:** a "Why this answer" panel. It shows:
   - the graph path as a horizontal chain of entity pills and relation labels (`Ali —supervised by→ Dr Noor —member of→ Lab`);
   - the retrieval reasons (matched entity, recent, high-trust source);
   - a *Why not* tab listing excluded evidence with its reason ("Not used: Family calendar isn't selected").

   It opens under an answer on wide screens, and as a sheet on narrow ones.
9. **AbstainCard:** a calm card with a `CircleHelp` icon: "Your sources don't say." It lists what is missing and offers *Add a document* or *Connect a source*. It's styled as a designed outcome, not as an error.
10. **SourceIcon / SourceBadge:** the source-type icon with its tint and label (§4.1).
11. **SyncStatus:** a connector status dot, a word (Synced, Syncing, Needs reconnect, Stopped) and "last synced 3 min ago", for Calendar, Gmail and Drive.
12. **PipelineSteps:** a document's processing as steps (Uploaded → Parsed → Extracted → Indexed) with the current step animated and failures inline, for documents and uploads.

## 6. App shell and navigation

Replace the one-row top navigation with a **left sidebar plus a slim top bar**.

```
┌──────────────┬───────────────────────────────────────────────────────────┐
│ ◉ Autonoetic │  Memory / Fact                     [⌘K Search or ask…]  🔔 (A)│
│              ├───────────────────────────────────────────────────────────┤
│  Home        │                                                           │
│  Ask         │  Page header: serif title, one-line description, actions  │
│   Chat       │                                                           │
│  Know        │  Content                                                  │
│   Memory     │                                                           │
│   People     │                                                           │
│  Review   3  │                                                           │
│   Conflicts 2│                                                           │
│   Commitments│                                                           │
│   Identity  1│                                                           │
│   Suggestions│                                                           │
│   Insights   │                                                           │
│  Prepare     │                                                           │
│   Briefs     │                                                           │
│  Sources     │                                                           │
│   Documents  │                                                           │
│   Connections│                                                           │
│   Calendar   │                                                           │
│   Sources    │                                                           │
│ ──────────── │                                                           │
│  Settings    │                                                           │
│  Evaluation* │                                                           │
│ [Synthetic]  │                                                           │
└──────────────┴───────────────────────────────────────────────────────────┘
* evaluator role only, as today
```

- **Groups:** Home · Ask · Know · Review · Prepare · Sources, with Settings at the bottom. The routes are unchanged. `lib/sections.ts` gains a `group` field, and every section keeps its `href` and `label`, so the existing e2e navigation by role and name still works.
- **Count badges** on Review items, from the existing endpoints: open conflicts, pending identity reviews, commitments with an unclear owner, and unread insights (the existing bell count).
- **Top bar:**
  - breadcrumb;
  - a **command palette** (⌘K / Ctrl K): jump to any page, or type a question and press Enter to open Chat with it. Built on Radix Dialog; `cmdk` is optional;
  - the notification bell (existing link to Insights, same accessible label);
  - the account menu (name, theme, Settings, Sign out).
- **Synthetic account and Demo data:**
  - a quiet pill at the bottom of the sidebar;
  - the demo-data note becomes a slim, dismissible-per-session ribbon above the content, still `role="note"` with the same text;
  - the consent banner and offline banner keep their roles and texts in the new style.
- **Mobile (< 768 px):** the sidebar becomes a Sheet opened by the menu button, which keeps `aria-controls="main-nav"` and `aria-expanded`. The top bar stays.
- **Kept exactly:** the skip link as the first focusable element, `<main id="content">`, `nav aria-label="Main"`, `aria-current="page"` and sign-out clearing the query cache.

## 7. Screens

Each screen keeps its route, data and test hooks. The goal for each is stated first.

### 7.1 Sign in, Register, Google callback (`/sign-in`, `/register`, `/auth/google/callback`)
**Goal:** a first impression that says "trustworthy and beautiful".
- Split layout:
  - **left:** a brand panel with `--brand-gradient`, a large logo mark with faint orbit lines, the serif headline "Your memory, with its evidence.", and three short trust points with icons: *Every answer cites its source* · *You choose what is used* · *Delete means deleted*;
  - **right:** the form card.
- On mobile, the brand panel shrinks to a header band.
- The Google button keeps Google's own branding rules (white button with the official "G").
- The callback page shows a centred spinner card with "Signing you in…" and an error state with *Try again*.

### 7.2 Home (`/`): becomes "Today"
**Goal:** one look tells you what matters now. It uses existing endpoints only; if a number has no endpoint, the card is left out rather than a backend change made.
- The serif greeting "Good afternoon, Ayesha", then a large **Ask bar** that opens Chat with the question.
- Cards in a responsive grid:
  - **Next meeting** with *Prepare me*;
  - **Needs your review:** conflicts, identity matches and unclear owners, with counts linking to each;
  - **Commitments due soon**;
  - **Recently learned:** the newest memory items with state badges;
  - **Sources:** connector sync status;
  - **Suggestion:** at most one, from MVP1 10.
- New-user state: a 3-step onboarding checklist (*Upload a document* → *Connect Calendar or Gmail* → *Ask your first question*).

### 7.3 Chat (`/chat`): the centrepiece
**Goal:** answers that are visibly grounded and beautiful to read.
- A centred 720 px reading column.
- User messages are right-aligned, quiet bubbles. Answers are full-width cards, without bubbles, in `text-answer`, with inline **CitationChips** after each claim.
- Under each answer, an action row:
  - *Why this answer* (opens the WhyPanel);
  - *Sources (3)* (opens the EvidenceDrawer);
  - ratings with Undo (MVP2 10);
  - the TrustMeter.
- **Streaming:** a soft caret plus "Checking sources…" status text in the live region. The first-token wait shows step text ("Finding evidence → Checking claims → Writing") so a 5-second wait feels purposeful.
- **AbstainCard** for abstentions. Hedged or uncertain sentences get a dotted underline and a *Possible* badge.
- Composer: an auto-growing textarea, Enter to send and Shift+Enter for a new line, plus suggested-question chips when the chat is empty.

### 7.4 Memory (`/memory`, `/memory/[factId]`)
**List:**
- search, plus filter pills for type, state (Current / Earlier / Possible / Conflicting) and source;
- a dense, elegant table: subject, attribute, value, state badge, source icons, last changed;
- a row opens the detail page.

**Detail:**
- header: the value, large, with its StateBadge;
- left: a **TimeRail** of every version, then the EvidenceQuotes;
- right: an actions card with *Correct*, *Delete* (with the existing verification) and "Used in: 4 answers, 1 brief".

### 7.5 People (`/people`, `/people/[entityId]`, `/people/review`)
- **People:** a grid of person cards (initials Avatar, name, role and organisation, facts, mentions), a search field, and a "3 possible duplicates → Review" banner when there are pending reviews.
- **Person:**
  - a profile header;
  - tabs: *Overview*, *Relationships*, *Facts*, *Commitments* and *Mentions*;
  - **Relationships** grouped as Current / Possible / Former, each with its evidence;
  - an optional small radial SVG of the person's relationships (built only if time allows).
- **Identity review:**
  - two candidate cards side by side, with their matching and differing evidence highlighted;
  - large decision buttons *Merge*, *Keep separate* and *Not sure*, with keyboard shortcuts (M / S / N) and a progress indicator ("2 of 5").

### 7.6 Conflicts (`/conflicts`)
**ConflictCard:**
- the disputed fact as the title;
- each value as a column with its SourceBadge, date, EvidenceQuote and the authority reason in plain words ("Newer email from the project lead");
- the system's current pick marked;
- the user's choice buttons, kept as a correction.

Tabs *Open* / *Resolved*, with the resolution history on a TimeRail.

### 7.7 Commitments (`/commitments`)
- Segmented tabs: *Open*, *Done*, *Cancelled*, plus a filter *Owner unclear*.
- Rows: the commitment text, an owner Avatar (or a *Owner unclear* Possible badge with a **Confirm owner** button), a due-date chip (overdue in the conflict colour, due soon in the possible colour) and the source chip.
- The page states clearly: "Nothing is assigned silently and no one else is contacted."

### 7.8 Briefs (`/briefs`, `/briefs/[briefId]`)
- **List:** upcoming meetings as cards (time, title, participants' avatars), with *Prepare me* or *Open brief*.
- **Brief detail:** laid out like a document in the 720 px column:
  - header: the meeting, time and participants;
  - sections *Purpose*, **What changed** (ChangeDiff rows), *Open commitments*, *Questions to raise*, *Talking points*;
  - every item has CitationChips;
  - the structured-only fallback shows a quiet note: "Some sections were left out because they couldn't be checked against your sources."
  - *Prepare me* shows PipelineSteps while it runs.

### 7.9 Suggestions and Insights (`/suggestions`, `/insights`)
- **Suggestions:** one hero card containing:
  - the suggestion;
  - **Why now**;
  - its evidence chips;
  - controls: *Useful*, *Not now*, *Snooze topic*, *Never this kind*.
- **Insights:** a feed grouped by day, with unread dots, the snooze menu per item, topic or kind, and an empty state.

### 7.10 Documents (`/documents`)
- A large dropzone (PDF, DOCX, TXT, EML, with batch upload).
- The documents table: type icon, name, size, PipelineSteps status, version, and actions (*Replace*, *Delete*).
- The deletions panel restyled as a verification timeline ("Deleted → Removed from index → Verified").
- Long-running parse message after 10 s (wireframes rule 2).

### 7.11 Connections and Calendar (`/connections`, `/calendar`)
- **Connections:** three provider cards (Google Calendar, Gmail, Google Drive). Each shows:
  - the provider logo or icon;
  - SyncStatus;
  - what it can read, in plain words ("Only the labels you choose, read-only");
  - selected labels or files as chips;
  - actions *Choose labels* / *Pick files* (the real Picker, unchanged), *Sync now*, *Stop and exclude* and *Disconnect*;
  - the Testing-mode re-authorisation date shown as "Reconnect by 20 Dec".
- **Calendar:** the connection card on top, then upcoming events grouped by day on a light day rail, each event marking whether it is eligible ("Not used: calendar not selected").

### 7.12 Sources (`/sources`)
An eligibility matrix: one row per source and columns *Answers*, *Suggestions*, *Briefs*. Each cell shows ✓ Used, or 🔒 with the reason, in words, from the API. A legend sits above the matrix.

### 7.13 Settings (`/settings`)
- A left sub-navigation: *Profile*, *Sign-in methods*, *Sessions*, *Privacy and consents*, *Explanation trust* (`#trust` anchor kept), *Appearance* (theme) and *Data and deletion*.
- Each panel is a card with clear destructive zones.

### 7.14 Evaluation (`/evaluation`, evaluator role)
- Metric StatTiles, each with the value, its target and met or not.
- The run list as a table, and the case drill-down.
- Charts use the tokens: primary for condition C, ink greys for the baselines, the target as a dashed line, and an accessible table beside every chart.

### 7.15 System states
- New `not-found.tsx` and `error.tsx` in the brand style (logo mark, one sentence, *Go home* / *Retry*).
- Offline banner, loading skeletons for every panel, and toasts for background results.

## 8. Rules the redesign must keep

1. **No behaviour change.** Frontend only. Routes, API calls, query keys, idempotency keys, consent and eligibility logic, the CSP and the security headers stay as they are. If a screen needs backend data that doesn't exist, the screen does without it, and the gap is listed in the PR.
2. **Tests:** never weaken or delete an assertion. Playwright finds elements by role and accessible name, so keep the accessible names. When visible text changes on purpose, update the selector in the same commit and say so. axe stays clean.
3. **CSP:** fonts via `next/font` (self-hosted), no external images, scripts or styles, and any inline script carries the nonce. Inline `style` attributes are allowed (`style-src-attr`).
4. **Google branding:** the Sign-In button and the Drive Picker keep Google's required look.
5. **Wireframe rules 1–7** ([wireframes.md](wireframes.md#rules-for-every-screen)) apply to every screen.
6. **Performance:** no layout shift from fonts (`display: swap` with size-adjusted fallbacks), no large client bundles (lazy-load the command palette and the relationship SVG), and skeletons instead of blank screens.
7. **Commits** as zarshamwaleed with no AI attribution. Small `style(web):`, `feat(web):` and `fix(web):` commits, each with the checks green.

## 9. Quality gates (after every phase)

- Web lint, type check, unit tests (Vitest), Playwright e2e and axe all pass.
- Screenshots of every changed page at 1440 × 900 and 390 × 844, in light and dark, saved for review. A side-by-side before/after for the PR.
- Keyboard pass on the changed pages: tab order, visible focus, Escape closes drawers and dialogs, and focus returns to the trigger.
- The contrast script passes.

## 10. Implementation phases

Tokens come first, so each later phase only improves what is already consistent. If time runs out at any point, every screen already wears the new colours, type and components, so nothing looks broken.

| Phase | Content | Target |
|---|---|---|
| **0. Audit** | Run the app with demo data on mock providers and scripted models; screenshot every page and state (the "before" set); commit this plan to the branch | Tue 15 Dec |
| **1. Foundation** | Tokens (§4), fonts, the logo and favicon, base components (§5.1), signature components (§5.2) with unit tests, the contrast script | Tue night |
| **2. Shell and entry** | Sidebar, top bar, command palette, mobile sheet (§6); sign-in, register and callback (§7.1); Home "Today" (§7.2); `not-found` and `error` | Wed morning |
| **3. Demo path: MVP 1** | Chat with citations, the evidence drawer, the WhyPanel and the AbstainCard (§7.3); Memory and fact detail (§7.4); Documents (§7.10); Connections and Calendar (§7.11) | Wed midday |
| **4. Demo path: MVP 2** | People, person and identity review (§7.5); Conflicts (§7.6); Commitments (§7.7); Briefs (§7.8) | Wed afternoon |
| **Freeze** | **Wed 16 Dec 20:00 PKT**: only fixes for breakage after this; PR with before/after screenshots | |
| **5. Completion** | Suggestions and Insights (§7.9), Sources (§7.12), Settings with the theme switch (§7.13), Evaluation (§7.14), the dark-mode polish pass, the relationship SVG | After the pre-defense |

**Cut order if behind:** the relationship SVG first, then the command palette (keep the search button linking to Chat), then the theme switch (keep following the system), then the Phase 5 screens. Never cut: the tokens, the shell, Chat and its evidence, the brief detail, and the green tests.

## 11. Done when

- Every page uses the tokens, the shell and the shared components; no leftover default grey shadcn styling.
- The concept is visible: citations and the evidence drawer on every grounded claim; TimeRails on facts, people and briefs; state badges with one vocabulary; designed abstention.
- Light and dark pass contrast; axe, lint, type check, unit and Playwright are all green.
- Before/after screenshots are attached to the PR, and the demo walk-through of MVP 1, then MVP 2, runs from the sidebar without dead ends.
