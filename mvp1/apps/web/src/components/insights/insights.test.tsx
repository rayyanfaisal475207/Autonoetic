import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Insight, InsightSnooze } from "@/lib/api";
import { badgeLabel, parseBadge, snoozeText, useUnreadCount } from "@/lib/notifications";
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
    mockApi({ "GET /api/v1/notifications": { status: 200, body: { items: [], unread: 0 } } });
    const view = renderWithQuery(<Badge />);
    expect(await screen.findByText("Insights, none unread")).toBeInTheDocument();
    const source = FakeEventSource.last!;
    expect(source.url).toBe("/api/v1/notifications/stream");
    act(() => source.emit("notifications.badge", '{"event":"notifications.badge","unread":2}'));
    await waitFor(() => expect(screen.getByText("Insights, 2 unread")).toBeInTheDocument());
    view.unmount();
    expect(source.closed).toBe(true);
  });
});
