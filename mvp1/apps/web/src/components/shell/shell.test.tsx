// First: test/render mocks next/navigation for the components imported below.
import { mockApi, renderWithQuery, router, search } from "@/test/render";

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import { AppShell } from "@/components/app-shell";
import { ChatView } from "@/components/chat/chat-view";
import { greeting } from "@/components/overview";
import { crumbsFor } from "@/components/shell/breadcrumb";
import { askHref, CommandPalette } from "@/components/shell/command-palette";
import type { Me } from "@/lib/api";
import { currentHref, EVALUATION_SECTION, navItems, SECTIONS } from "@/lib/sections";
import { expectAccessible } from "@/test/axe";

const ME: Me = { id: "u1", email: "ayesha@example.edu", display_name: "Ayesha", timezone: "Asia/Karachi", data_class: "synthetic" } as Me;
const items = navItems(SECTIONS);

afterEach(() => {
  router.push.mockReset();
  router.replace.mockReset();
  search.value = new URLSearchParams();
  document.documentElement.removeAttribute("data-theme");
  window.localStorage.clear();
});

describe("navigation model", () => {
  it("groups every section and adds Identity review under Review, keeping routes and labels", () => {
    expect(items.map((i) => i.href)).toEqual([
      "/chat", "/memory", "/people", "/observations", "/conflicts", "/commitments", "/people/review",
      "/suggestions", "/briefing", "/insights", "/briefs", "/goals", "/plans", "/documents",
      "/connections", "/calendar", "/sources", "/settings",
    ]);
    for (const section of SECTIONS) expect(items.find((i) => i.href === section.href)?.label).toBe(section.label);
    expect(navItems([...SECTIONS, EVALUATION_SECTION]).at(-1)?.href).toBe("/evaluation");
  });

  it("marks the most specific entry as current", () => {
    expect(currentHref("/people/review", items)).toBe("/people/review");
    expect(currentHref("/people/e1", items)).toBe("/people");
    expect(currentHref("/memory/f1", items)).toBe("/memory");
    expect(currentHref("/nowhere", items)).toBeNull();
  });

  it("builds the breadcrumb: group, section, detail", () => {
    expect(crumbsFor("/memory/f1", items, "/memory")).toEqual([
      { label: "Know" },
      { label: "Memory", href: "/memory" },
      { label: "Fact" },
    ]);
    expect(crumbsFor("/sources", items, "/sources")).toEqual([{ label: "Sources" }]);
    expect(crumbsFor("/settings", items, "/settings")).toEqual([{ label: "Settings" }]);
    expect(crumbsFor("/", items, "/")).toEqual([{ label: "Home" }]);
  });

  it("greets by the hour in the user's time zone", () => {
    const at = new Date("2026-12-15T04:00:00Z"); // 09:00 in Karachi, 23:00 the day before in New York
    expect(greeting("Asia/Karachi", at)).toBe("Good morning");
    expect(greeting("America/New_York", at)).toBe("Good evening");
    expect(greeting("Asia/Karachi", new Date("2026-12-15T10:00:00Z"))).toBe("Good afternoon");
    expect(greeting("Not/AZone", at)).toMatch(/^Good (morning|afternoon|evening)$/);
  });
});

describe("AppShell", () => {
  function api(overrides: Record<string, { status: number; body?: unknown }> = {}) {
    return mockApi({
      "GET /api/v1/consents": { status: 200, body: [{ id: "c1", consent_type: "product", version: "1.0", granted_at: "2026-11-20T08:00:00Z", withdrawn_at: null }] },
      "GET /api/v1/notifications": { status: 200, body: { items: [], unread: 2 } },
      "GET /api/v1/conflicts": { status: 200, body: { cards: [], open_count: 3, resolved_count: 0 } },
      "GET /api/v1/identity-review": { status: 200, body: [] },
      "GET /api/v1/commitments": { status: 200, body: [] },
      "POST /api/v1/auth/logout": { status: 204 },
      "GET /api/v1/health": { status: 200, body: health("ok") },
      ...overrides,
    });
  }

  function health(model: "ok" | "degraded") {
    const not_closed = model === "ok" ? [] : [{ route: "answer", target: "ollama:qwen3.5:4b", state: "open" }];
    return { status: model, version: "0.1.0", environment: "development", components: { model: { status: model, detail: { circuits: 1, not_closed } } } };
  }

  it("shows the degraded-model banner only while /health says the model is degraded (REQ-4.22-05)", async () => {
    api({ "GET /api/v1/health": { status: 200, body: health("degraded") } });
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    expect(await screen.findByText("Autonoetic's AI is having trouble.")).toBeInTheDocument();
    expect(screen.getByText(/backup AI or a fixed template/).closest("[role=status]")).not.toBeNull();
    await expectAccessible();
  });

  it("shows no model banner while the model is ok", async () => {
    const calls = api();
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    await waitFor(() => expect(calls.some((c) => c.path === "/api/v1/health")).toBe(true));
    expect(screen.queryByText("Autonoetic's AI is having trouble.")).not.toBeInTheDocument();
  });

  it("shows the grouped sidebar with counts said in words, and stays accessible", async () => {
    api();
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("list", { name: "Review" })).toBeInTheDocument();
    const conflicts = within(nav).getByRole("link", { name: "Conflicts" });
    await waitFor(() => expect(conflicts).toHaveAccessibleDescription("3 open"));
    await waitFor(() => expect(screen.getByRole("link", { name: "Insights, 2 unread" })).toBeInTheDocument());
    expect(within(nav).getByRole("link", { name: "Insights" })).toHaveAccessibleDescription("2 unread");
    expect(screen.getByText("Synthetic account")).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveAttribute("id", "content");
    await expectAccessible();
  });

  it("opens the phone menu with the button that controls the Main navigation", async () => {
    api();
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    const button = screen.getByRole("button", { name: "Menu" });
    expect(button).toHaveAttribute("aria-controls", "main-nav");
    expect(button).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    await userEvent.keyboard("{Escape}");
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveFocus();
  });

  it("signs out from the account menu and sets the theme there", async () => {
    const calls = api();
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    await userEvent.click(screen.getByRole("button", { name: "Account: Ayesha" }));
    await userEvent.click(await screen.findByRole("menuitemradio", { name: "Dark" }));
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(window.localStorage.getItem("autonoetic-theme")).toBe("dark");
    await userEvent.click(screen.getByRole("button", { name: "Account: Ayesha" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/sign-in"));
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/v1/auth/logout")).toBe(true);
  });
});

describe("Search or ask", () => {
  it("opens with Ctrl K, closes with Escape and gives focus back", async () => {
    mockApi({ "GET /api/v1/consents": { status: 200, body: [] } });
    renderWithQuery(<AppShell me={ME}>content</AppShell>);
    const bell = screen.getByRole("link", { name: /^Insights,/ });
    bell.focus();
    await userEvent.keyboard("{Control>}k{/Control}");
    const box = await screen.findByRole("combobox", { name: "Search pages or ask a question" });
    await waitFor(() => expect(box).toHaveFocus());
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("combobox")).toBeNull());
    expect(bell).toHaveFocus();
  });

  it("opens Chat with a typed question, and jumps to a page by name", async () => {
    renderWithQuery(<CommandPalette open onOpenChange={() => {}} items={items} />);
    const box = screen.getByRole("combobox", { name: "Search pages or ask a question" });
    await userEvent.type(box, "When is the midterm?{Enter}");
    expect(router.push).toHaveBeenCalledWith(askHref("When is the midterm?"));
    expect(askHref(" When is the midterm? ")).toBe("/chat?q=When%20is%20the%20midterm%3F");

    await userEvent.clear(box);
    await userEvent.type(box, "confl{ArrowDown}{Enter}");
    expect(router.push).toHaveBeenLastCalledWith("/conflicts");
  });

  it("puts a question from ?q= into the composer without sending it", async () => {
    const calls = mockApi({ "GET /api/v1/chat/sessions": { status: 200, body: [] } });
    search.value = new URLSearchParams("q=When is the midterm?");
    renderWithQuery(<ChatView />);
    expect(await screen.findByLabelText("Your question")).toHaveValue("When is the midterm?");
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });
});
