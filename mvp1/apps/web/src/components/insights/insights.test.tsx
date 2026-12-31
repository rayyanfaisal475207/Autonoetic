import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Insight, InsightSnooze } from "@/lib/api";
import { badgeLabel, parseBadge, snoozeText, useUnreadCount } from "@/lib/notifications";
import { expectAccessible } from "@/test/axe";
import { CHECKIN_ITEM, CHECKPOINT, feedItem, goal, GOAL2_ID, scheduled, SUGG1, suggestion, summary } from "@/test/mvp3-fixtures";
import { mockApi, renderWithQuery } from "@/test/render";

import { InsightsView } from "./insights-view";

const N1 = "6b000000-0000-4000-8000-000000000001";
const N2 = "6b000000-0000-4000-8000-000000000002";
const ITEM = "1d000000-0000-4000-8000-000000000003";

function insight(overrides: Partial<Insight> = {}): Insight {
  return {
    id: N1,
    kind: "suggestion",
    suggestion_id: "5a000000-0000-4000-8000-000000000001",
    need_type: "deadline_at_risk",
    topic_key: "deadline_at_risk:f1",
    title: "FYP Proposal submission is due Thursday 17:00",
    body: "Your sources state the deadline as Thursday 8 January 2026, 17:00.",
    status: "unread",
    created_at: "2026-01-07T06:00:00Z",
    read_at: null,
    items: [{ id: ITEM, title: "FYP proposal.txt" }],
    ...overrides,
  };
}

const WITHDRAWN = insight({
  id: N2,
  status: "withdrawn",
  title: "Withdrawn insight",
  body: "A source it cited was deleted.",
  items: [],
  topic_key: "deadline_at_risk:f2",
});

describe("InsightsView", () => {
  it("lists the feed with read state, marks one and then all as read", async () => {
    const calls = mockApi({
      "GET /api/v1/notifications": { status: 200, body: { items: [insight(), insight({ id: "n3", title: "Second" }), WITHDRAWN], unread: 2 } },
      "GET /api/v1/snoozes": { status: 200, body: [] },
      [`POST /api/v1/notifications/${N1}/read`]: { status: 200, body: insight({ status: "read", read_at: "2026-01-07T07:00:00Z" }) },
      "POST /api/v1/notifications/read-all": { status: 200, body: { unread: 0 } },
    });
    renderWithQuery(<InsightsView />);
    const first = await screen.findByRole("article", { name: "FYP Proposal submission is due Thursday 17:00" });
    expect(within(first).getByText("New")).toBeInTheDocument();
    expect(screen.getByText("2 unread")).toBeInTheDocument();

    // A withdrawn item keeps no source text and offers no controls.
    const gone = screen.getByRole("article", { name: "Withdrawn insight" });
    expect(within(gone).getByText("A source it cited was deleted.")).toBeInTheDocument();
    expect(within(gone).queryByRole("button")).toBeNull();

    const user = userEvent.setup();
    await user.click(within(first).getByRole("button", { name: "Mark as read" }));
    expect(await within(first).findByText("Read")).toBeInTheDocument();
    expect(screen.getByText("1 unread")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Mark all as read" }));
    expect(await screen.findByText("All read")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark all as read" })).toBeDisabled();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      `/api/v1/notifications/${N1}/read`,
      "/api/v1/notifications/read-all",
    ]);
  });

  it("snoozes one cited item for three days, lists it and can end it", async () => {
    const snoozes: InsightSnooze[] = [];
    const calls = mockApi({
      "GET /api/v1/notifications": { status: 200, body: { items: [insight()], unread: 1 } },
      "GET /api/v1/snoozes": () => ({ status: 200, body: snoozes }),
      "POST /api/v1/snoozes": (call) => {
        const body = call.body as { scope: InsightSnooze["scope"]; target: string };
        const row = { id: "s1", scope: body.scope, target: body.target, until: "2026-01-10T06:00:00Z", created_at: "2026-01-07T06:00:00Z" };
        snoozes.push(row);
        return { status: 201, body: row };
      },
      "DELETE /api/v1/snoozes/s1": () => {
        snoozes.length = 0;
        return { status: 204 };
      },
    });
    renderWithQuery(<InsightsView />);
    const user = userEvent.setup();
    const article = await screen.findByRole("article", { name: /FYP Proposal/ });
    const open = within(article).getByRole("button", { name: "Snooze…" });
    expect(open).toHaveAttribute("aria-expanded", "false");
    await user.click(open);
    const what = within(article).getByRole("group", { name: "Snooze what?" });
    expect(within(what).getByRole("radio", { name: "Insights about this" })).toBeChecked();
    expect(within(what).getByRole("radio", { name: "All deadline insights" })).toBeInTheDocument();
    await user.click(within(what).getByRole("radio", { name: "Only insights citing “FYP proposal.txt”" }));
    await user.selectOptions(within(article).getByRole("combobox", { name: "For" }), "3 days");
    await user.click(within(article).getByRole("button", { name: "Snooze" }));
    expect(await within(article).findByRole("status")).toHaveTextContent(/checked again/);
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ scope: "item", target: ITEM, hours: 72 });

    const held = screen.getByRole("region", { name: "Snoozed" });
    expect(await within(held).findByText("Insights citing “FYP proposal.txt”")).toBeInTheDocument();
    await user.click(within(held).getByRole("button", { name: "End snooze" }));
    expect(await within(held).findByText("Nothing is snoozed.")).toBeInTheDocument();
  });
});

describe("InsightsView, MVP 3 additions", () => {
  const routes = () => ({
    "GET /api/v1/notifications": { status: 200, body: { items: [feedItem(), CHECKIN_ITEM], unread: 2 } },
    "GET /api/v1/snoozes": { status: 200, body: [] },
    "GET /api/v1/suggestions": { status: 200, body: [suggestion()] },
    "GET /api/v1/goals": { status: 200, body: [summary(goal({ goal_id: GOAL2_ID, title: "HCI prototype" }))] },
    "GET /api/v1/checkpoints": { status: 200, body: [CHECKPOINT] },
    "GET /api/v1/notifications/scheduled": {
      status: 200,
      body: [
        scheduled(),
        scheduled({ notification_id: "6c000000-0000-4000-8000-000000000002", status: "cancelled", cancel_reason: "EVIDENCE_DELETED", cancelled_at: "2027-03-01T09:00:00Z" }),
      ],
    },
  });

  it("shows the band, why now, citations, a check-in link, what is coming up and what was not sent", async () => {
    mockApi(routes());
    const view = renderWithQuery(<InsightsView />);
    const user = userEvent.setup();
    const item = await screen.findByRole("article", { name: "Thesis chapter 3: 5 h spare left" });
    expect(await within(item).findByText("High priority")).toBeInTheDocument();
    expect(within(item).getByText("Notified you")).toBeInTheDocument();
    expect(within(item).getByText("Why now: your supervisor moved the date 3 days earlier.")).toBeInTheDocument();
    expect(within(item).getByRole("button", { name: "Citation 1: Thesis plan.pdf, page 2" })).toBeInTheDocument();
    expect(within(item).getByRole("link", { name: "Plan it" })).toHaveAttribute("href", "/plans");

    const checkIn = screen.getByRole("article", { name: "Check in: HCI prototype" });
    expect(await within(checkIn).findByRole("link", { name: "Answer the check-in on the goal" })).toHaveAttribute(
      "href",
      `/goals/${GOAL2_ID}#check-in`,
    );

    const waiting = screen.getByRole("region", { name: "Waiting for your answer" });
    expect(await within(waiting).findByRole("article", { name: "How did it go?" })).toBeInTheDocument();

    const coming = screen.getByRole("region", { name: "Coming up" });
    expect(await within(coming).findByText(/Notifies you at .*, if it still applies then/)).toBeInTheDocument();
    await user.click(within(coming).getByText("Not sent (1)"));
    expect(within(coming).getByText(": A source it cited was deleted.")).toBeInTheDocument();
    await expectAccessible(view.container);
  });

  it("explains why an item is shown, and takes not now and a convincing rating", async () => {
    const calls = mockApi({
      ...routes(),
      "POST /api/v1/feedback": (call) => {
        const body = call.body as { feedback_type: string };
        return {
          status: 200,
          body: { id: "fb1", feedback_type: body.feedback_type, handler_status: "applied", result: {}, target_id: SUGG1, target_type: "suggestion", undo_until: "2099-01-01T00:00:00Z" },
        };
      },
    });
    renderWithQuery(<InsightsView />);
    const user = userEvent.setup();
    const item = await screen.findByRole("article", { name: "Thesis chapter 3: 5 h spare left" });
    await user.click(await within(item).findByRole("button", { name: "Why you see this" }));
    const panel = await screen.findByRole("dialog", { name: "Why you see this" });
    expect(within(panel).getByText("because of what it rests on:")).toBeInTheDocument();
    await user.click(within(panel).getByText("Why not something else?"));
    expect(within(panel).getByText(/Ask for a check-in/)).toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.click(within(item).getByRole("button", { name: "Not now" }));
    expect(await within(item).findByText(/Okay, not now/)).toBeInTheDocument();
    await user.click(within(item).getByRole("button", { name: "Partly" }));
    expect(await within(item).findByText(/Thanks, noted/)).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/api/v1/feedback").map((c) => (c.body as { feedback_type: string }).feedback_type)).toEqual([
      "not_now",
      "partial",
    ]);
  });

  it("gives each panel its own error with retry", async () => {
    let fail = true;
    mockApi({
      ...routes(),
      "GET /api/v1/suggestions": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: [suggestion()] }),
      "GET /api/v1/notifications/scheduled": () => (fail ? { status: 500, body: { status: 500, code: "internal_error" } } : { status: 200, body: [] }),
    });
    renderWithQuery(<InsightsView />);
    const user = userEvent.setup();
    expect(await screen.findByText("Why now and the controls of each item couldn't load")).toBeInTheDocument();
    expect(await screen.findByText("The schedule couldn't load")).toBeInTheDocument();
    // The feed itself still shows.
    expect(screen.getByRole("article", { name: "Thesis chapter 3: 5 h spare left" })).toBeInTheDocument();
    fail = false;
    for (const retry of screen.getAllByRole("button", { name: "Retry" })) await user.click(retry);
    expect(await screen.findByText("Nothing is scheduled. Each item is checked again before it is shown.")).toBeInTheDocument();
    expect(await screen.findByText("High priority")).toBeInTheDocument();
  });
});

describe("identity review items", () => {
  it("shows a review item as an identity review, snoozable only on its own topic", async () => {
    mockApi({
      "GET /api/v1/notifications": {
        status: 200,
        body: {
          items: [
            insight({
              kind: "identity_review",
              suggestion_id: null,
              need_type: "identity_review",
              topic_key: "identity:c1",
              title: "Are these the same person?",
              body: "Two people in your sources may be the same person.",
              items: [],
            }),
          ],
          unread: 1,
        },
      },
      "GET /api/v1/snoozes": { status: 200, body: [] },
    });
    renderWithQuery(<InsightsView />);
    const article = await screen.findByRole("article", { name: "Are these the same person?" });
    expect(within(article).getByText(/^Identity review ·/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(within(article).getByRole("button", { name: "Snooze…" }));
    expect(within(article).getByRole("radio", { name: "Insights about this" })).toBeInTheDocument();
    expect(within(article).queryByRole("radio", { name: /^All / })).toBeNull();
  });
});

describe("notifications helpers", () => {
  it("reads badge events and names snoozes", () => {
    expect(parseBadge('{"event":"notifications.badge","unread":3}')).toBe(3);
    expect(parseBadge("not json")).toBeNull();
    expect(parseBadge('{"unread":-1}')).toBeNull();
    expect(badgeLabel(0)).toBe("Insights, none unread");
    expect(badgeLabel(2)).toBe("Insights, 2 unread");
    const feed = [insight()];
    expect(snoozeText({ scope: "need_type", target: "meeting_prep_due" })).toBe("All meeting preparation insights");
    expect(snoozeText({ scope: "topic", target: "deadline_at_risk:f1" }, feed)).toBe("Insights about “FYP Proposal submission is due Thursday 17:00”");
    expect(snoozeText({ scope: "topic", target: "other" }, feed)).toBe("Insights about one topic");
    expect(snoozeText({ scope: "item", target: ITEM }, feed)).toBe("Insights citing “FYP proposal.txt”");
  });
});

class FakeEventSource {
  static last: FakeEventSource | undefined;
  listeners = new Map<string, (e: MessageEvent<string>) => void>();
  closed = false;
  constructor(public url: string) {
    FakeEventSource.last = this;
  }
  addEventListener(type: string, fn: (e: MessageEvent<string>) => void) {
    this.listeners.set(type, fn);
  }
  removeEventListener(type: string) {
    this.listeners.delete(type);
  }
  close() {
    this.closed = true;
  }
  emit(type: string, data: string) {
    this.listeners.get(type)?.(new MessageEvent(type, { data }));
  }
}

function Badge() {
  return <p>{badgeLabel(useUnreadCount())}</p>;
}

describe("useUnreadCount", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("starts from the feed and follows the badge stream", async () => {
    vi.stubGlobal("EventSource", FakeEventSource);
    const calls = mockApi({ "GET /api/v1/notifications": { status: 200, body: { items: [], unread: 0 } } });
    const view = renderWithQuery(<Badge />);
    expect(await screen.findByText("Insights, none unread")).toBeInTheDocument();
    const source = FakeEventSource.last!;
    expect(source.url).toBe("/api/v1/notifications/stream");
    act(() => source.emit("notifications.badge", '{"event":"notifications.badge","unread":2}'));
    await waitFor(() => expect(screen.getByText("Insights, 2 unread")).toBeInTheDocument());
    // A new item arrives as IDs only; the feed is read again.
    const before = calls.length;
    act(() => source.emit("notification.created", JSON.stringify({ notification_id: N1, kind: "suggestion", need_type: "deadline_at_risk", interrupt: true })));
    await waitFor(() => expect(calls.length).toBeGreaterThan(before));
    view.unmount();
    expect(source.closed).toBe(true);
  });
});
