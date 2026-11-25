import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Consent, Profile, UserSession } from "@/lib/api";
import { PRODUCT_TERMS } from "@/lib/terms";
import { mockApi, renderWithQuery } from "@/test/render";

import { ConsentsPanel } from "./consents-panel";
import { ProfileForm } from "./profile-form";
import { SessionsPanel } from "./sessions-panel";

const PROFILE: Profile = {
  id: "u1",
  email: "ayesha@example.edu",
  display_name: "Ayesha",
  timezone: "Asia/Karachi",
  locale: "en",
  data_class: "synthetic",
  preferred_format: null,
  notification_mode: "balanced",
  quiet_hours: null,
  critical_opt_in: false,
  language_prefs: ["en"],
};

describe("ProfileForm", () => {
  it("sends only the fields that changed", async () => {
    const calls = mockApi({
      "GET /api/v1/profile": { status: 200, body: PROFILE },
      "PATCH /api/v1/profile": (call) => ({ status: 200, body: { ...PROFILE, ...(call.body as object) } }),
    });
    renderWithQuery(<ProfileForm />);
    const save = await screen.findByRole("button", { name: "Save profile" });
    expect(save).toBeDisabled(); // nothing changed yet
    await userEvent.click(screen.getByLabelText("Roman Urdu"));
    await userEvent.click(screen.getByLabelText("No notifications during quiet hours"));
    await userEvent.click(screen.getByRole("radio", { name: /Minimal/ }));
    await userEvent.click(save);
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    const patch = calls.find((c) => c.method === "PATCH");
    expect(patch?.body).toEqual({
      notification_mode: "minimal",
      quiet_hours: { start: "22:00", end: "07:00" },
      language_prefs: ["en", "ur-Latn"],
    });
  });

  it("needs at least one language and shows the API's validation message", async () => {
    mockApi({
      "GET /api/v1/profile": { status: 200, body: PROFILE },
      "PATCH /api/v1/profile": { status: 422, body: { status: 422, code: "validation_failed", detail: "unknown IANA timezone" } },
    });
    renderWithQuery(<ProfileForm />);
    await userEvent.click(await screen.findByLabelText("English"));
    expect(screen.getByText("Choose at least one language.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save profile" })).toBeDisabled();
    await userEvent.click(screen.getByLabelText("English"));
    await userEvent.clear(screen.getByLabelText("Display name"));
    await userEvent.type(screen.getByLabelText("Display name"), "A. Malik");
    await userEvent.click(screen.getByRole("button", { name: "Save profile" }));
    expect(await screen.findByText("unknown IANA timezone")).toBeInTheDocument();
  });
});

describe("SessionsPanel", () => {
  const sessions: UserSession[] = [
    { id: "s1", created_at: "2026-11-25T08:00:00Z", last_seen_at: "2026-11-25T09:00:00Z", expires_at: "2026-12-02T08:00:00Z", current: true },
    { id: "s2", created_at: "2026-11-20T08:00:00Z", last_seen_at: "2026-11-21T09:00:00Z", expires_at: "2026-11-27T08:00:00Z", current: false },
  ];

  it("marks this device and signs out another session", async () => {
    let list = sessions;
    const calls = mockApi({
      "GET /api/v1/sessions": () => ({ status: 200, body: list }),
      "POST /api/v1/sessions/s2/revoke": () => {
        list = sessions.slice(0, 1);
        return { status: 204 };
      },
    });
    renderWithQuery(<SessionsPanel />);
    expect(await screen.findByText("This device")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Sign out the session/ })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: /^Sign out the session/ }));
    expect(await screen.findByText("No other sessions.")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/v1/sessions/s2/revoke")).toBe(true);
  });
});

describe("ConsentsPanel", () => {
  const product: Consent = {
    id: "c1",
    consent_type: "product",
    version: "1.0",
    granted_at: "2026-11-20T08:00:00Z",
    withdrawn_at: null,
  };

  it("withdraws only after confirming, then offers the terms again", async () => {
    let consents: Consent[] = [product];
    const calls = mockApi({
      "GET /api/v1/consents": () => ({ status: 200, body: consents }),
      "GET /api/v1/sources": { status: 200, body: [] },
      "POST /api/v1/consents/c1/withdraw": () => {
        consents = [{ ...product, withdrawn_at: "2026-11-25T10:00:00Z" }];
        return { status: 204 };
      },
      "POST /api/v1/consents": (call) => {
        consents = [...consents, { ...product, id: "c2", granted_at: "2026-11-25T11:00:00Z" }];
        return { status: 201, body: { ...product, id: "c2", ...(call.body as object) } };
      },
    });
    renderWithQuery(<ConsentsPanel />);
    await userEvent.click(await screen.findByRole("button", { name: "Withdraw Product terms" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("stops using all of your data");
    await userEvent.click(within(dialog).getByRole("button", { name: "Keep" }));
    expect(calls.some((c) => c.path.endsWith("/withdraw"))).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Withdraw Product terms" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("Withdrawn")).toBeInTheDocument();
    const region = screen.getByRole("region", { name: `Product terms v${PRODUCT_TERMS.version}` });
    expect(region).toHaveTextContent(PRODUCT_TERMS.text.split("\n")[0] ?? "");

    await userEvent.click(screen.getByRole("button", { name: `Accept terms v${PRODUCT_TERMS.version}` }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST" && c.path === "/api/v1/consents")?.body).toEqual({
        consent_type: "product",
        version: PRODUCT_TERMS.version,
        consent_text: PRODUCT_TERMS.text,
      }),
    );
    expect(await screen.findAllByText("Active")).toHaveLength(1);
  });

  it("names source consents after their source", async () => {
    mockApi({
      "GET /api/v1/consents": {
        status: 200,
        body: [product, { ...product, id: "c3", consent_type: "source:22222222-2222-4222-8222-222222222222" }],
      },
      "GET /api/v1/sources": {
        status: 200,
        body: [
          {
            id: "22222222-2222-4222-8222-222222222222",
            source_type: "gcal_calendar",
            display_name: "FYP group",
            connection_status: "connected",
            retained_data_policy: "usable",
            retrieval_blocked_reason: "none",
            collection_started_at: null,
            permissions: {},
            eligible: {},
          },
        ],
      },
    });
    renderWithQuery(<ConsentsPanel />);
    expect(await screen.findByText("Google Calendar · FYP group")).toBeInTheDocument();
  });
});
