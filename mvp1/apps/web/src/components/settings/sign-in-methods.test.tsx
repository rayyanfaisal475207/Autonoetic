import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { SignInMethods } from "@/lib/api";
import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery } from "@/test/render";

import { SignInMethodsPanel } from "./sign-in-methods-panel";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const IDENTITY = {
  id: "g1",
  email: "ayesha.signin@example.edu",
  linked_at: "2026-12-10T08:00:00Z",
  last_sign_in_at: "2026-12-12T08:00:00Z",
};

beforeEach(() => navigateTo.mockReset());

describe("SignInMethodsPanel", () => {
  it("links Google only after the password, then leaves for Google", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/sign-in-methods": { status: 200, body: { password_set: true, google: [] } },
      "POST /api/v1/auth/google/link/start": {
        status: 200,
        body: { authorization_url: "http://localhost:8090/oidc/authorize?state=s1" },
      },
    });
    const { container } = renderWithQuery(<SignInMethodsPanel />);
    expect(await screen.findByText("Not linked.")).toBeInTheDocument();
    expect(screen.getByText(/doesn't connect your Calendar, Drive or Gmail/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Link Google account" }));
    await expectAccessible(container);
    const go = screen.getByRole("button", { name: "Continue to Google" });
    expect(go).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your Autonoetic password"), "correct horse battery staple");
    await userEvent.click(go);
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith("http://localhost:8090/oidc/authorize?state=s1"));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ password: "correct horse battery staple" });
  });

  it("shows a wrong password and stays", async () => {
    mockApi({
      "GET /api/v1/auth/sign-in-methods": { status: 200, body: { password_set: true, google: [] } },
      "POST /api/v1/auth/google/link/start": { status: 401, body: { status: 401, code: "unauthenticated" } },
    });
    renderWithQuery(<SignInMethodsPanel />);
    await userEvent.click(await screen.findByRole("button", { name: "Link Google account" }));
    await userEvent.type(screen.getByLabelText("Your Autonoetic password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Continue to Google" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That password is wrong.");
    expect(navigateTo).not.toHaveBeenCalled();
  });

  it("shows the linked account and unlinks it with the password", async () => {
    let methods: SignInMethods = { password_set: true, google: [IDENTITY] };
    const calls = mockApi({
      "GET /api/v1/auth/sign-in-methods": () => ({ status: 200, body: methods }),
      "POST /api/v1/auth/google/identities/g1/unlink": () => {
        methods = { password_set: true, google: [] };
        return { status: 204 };
      },
    });
    const { container } = renderWithQuery(<SignInMethodsPanel />);
    expect(await screen.findByText(/ayesha\.signin@example\.edu · linked/)).toBeInTheDocument();
    await expectAccessible(container);
    await userEvent.click(screen.getByRole("button", { name: "Unlink ayesha.signin@example.edu" }));
    await userEvent.type(screen.getByLabelText("Your Autonoetic password"), "correct horse battery staple");
    await userEvent.click(screen.getByRole("button", { name: "Unlink Google" }));
    expect(await screen.findByText("Not linked.")).toBeInTheDocument();
    const unlink = calls.find((c) => c.path.endsWith("/unlink"));
    expect(unlink?.body).toEqual({ password: "correct horse battery staple" });
    expect(unlink?.idempotencyKey).toBeTruthy();
  });

  it("offers no unlink when Google is the only way to sign in", async () => {
    mockApi({
      "GET /api/v1/auth/sign-in-methods": { status: 200, body: { password_set: false, google: [IDENTITY] } },
    });
    renderWithQuery(<SignInMethodsPanel />);
    expect(await screen.findByText("Google is your only way to sign in.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Unlink/ })).not.toBeInTheDocument();
    expect(screen.getByText("Not set")).toBeInTheDocument();
  });
});
