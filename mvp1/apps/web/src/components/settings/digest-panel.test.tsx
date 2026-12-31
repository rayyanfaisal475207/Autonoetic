import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Digest } from "@/lib/api";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";

import { DigestPanel } from "./digest-panel";

const READY: Digest = {
  enabled: false,
  available: true,
  address: "ayesha@student.example.edu",
  address_verified: true,
  last_sent_at: null,
};

describe("DigestPanel", () => {
  it("is off until turned on, and goes only to the holder's address", async () => {
    const calls = mockApi({
      "GET /api/v1/digest": { status: 200, body: READY },
      "PUT /api/v1/digest": { status: 200, body: { ...READY, enabled: true } },
    });
    const { container } = renderWithQuery(<DigestPanel />);
    const box = await screen.findByRole("checkbox", { name: "Send me an email digest" });
    expect(box).not.toBeChecked();
    expect(screen.getByText("ayesha@student.example.edu")).toBeInTheDocument();
    expect(screen.getByText(/never emails anyone else/)).toBeInTheDocument();
    await expectAccessible(container);
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await userEvent.click(box);
    await userEvent.click(save);
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ enabled: true });
    await waitFor(() => expect(screen.getByRole("checkbox")).toBeChecked());
  });

  it("can't be turned on without the operator's relay", async () => {
    mockApi({ "GET /api/v1/digest": { status: 200, body: { ...READY, available: false } } });
    renderWithQuery(<DigestPanel />);
    expect(await screen.findByText("Email isn't set up on this server.")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Send me an email digest" })).toBeDisabled();
  });

  it("asks for a verified address first", async () => {
    mockApi({ "GET /api/v1/digest": { status: 200, body: { ...READY, address_verified: false } } });
    renderWithQuery(<DigestPanel />);
    expect(await screen.findByText(/goes only to a verified address/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign-in methods" })).toHaveAttribute("href", "#sign-in-methods");
    expect(screen.getByRole("checkbox", { name: "Send me an email digest" })).toBeDisabled();
  });

  it("can always be turned off", async () => {
    const calls = mockApi({
      "GET /api/v1/digest": {
        status: 200,
        body: { ...READY, enabled: true, available: false, last_sent_at: "2026-03-02T13:00:00Z" },
      },
      "PUT /api/v1/digest": { status: 200, body: { ...READY, available: false } },
    });
    renderWithQuery(<DigestPanel />);
    const box = await screen.findByRole("checkbox", { name: "Send me an email digest" });
    expect(box).toBeEnabled();
    expect(screen.getByText(/^Last sent/)).toBeInTheDocument();
    await userEvent.click(box);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ enabled: false }));
  });
});
