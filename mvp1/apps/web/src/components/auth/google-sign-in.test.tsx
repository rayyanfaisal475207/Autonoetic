import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectAccessible } from "@/test/axe";
import { mockApi, renderWithQuery, router, search } from "@/test/render";
import { TERMS, TERMS_ROUTE } from "@/test/terms";

import { GoogleCallback } from "./google-callback";
import { GoogleSignInButton } from "./google-sign-in-button";
import { SignInForm } from "./sign-in-form";

const navigateTo = vi.fn();
vi.mock("@/lib/navigation", () => ({ navigateTo: (url: string) => navigateTo(url) }));

const GOOGLE_URL = "http://localhost:8090/oidc/authorize?client_id=mock-signin-client-id&state=s1";

beforeEach(() => {
  router.replace.mockReset();
  navigateTo.mockReset();
  search.value = new URLSearchParams();
});

describe("Continue with Google", () => {
  it("sits on the sign-in page, keeps the return path, and leaves for Google", async () => {
    search.value = new URLSearchParams("next=/documents");
    const calls = mockApi({
      "POST /api/v1/auth/google/start": { status: 200, body: { authorization_url: GOOGLE_URL } },
    });
    const { container } = renderWithQuery(<SignInForm />);
    await expectAccessible(container);
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    await waitFor(() => expect(navigateTo).toHaveBeenCalledWith(GOOGLE_URL));
    expect(calls[0]).toMatchObject({ method: "POST", body: { next: "/documents" } });
    expect(screen.getByRole("button", { name: "Opening Google…" })).toBeDisabled();
  });

  it("says when Google sign-in is off and points to the password form", async () => {
    mockApi({
      "POST /api/v1/auth/google/start": {
        status: 503,
        body: { status: 503, code: "service_unavailable", detail: "Google Sign-In is not configured" },
      },
    });
    renderWithQuery(<GoogleSignInButton />);
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use your email and password");
    expect(navigateTo).not.toHaveBeenCalled();
  });
});

describe("GoogleCallback", () => {
  it("posts the code once and returns a signed-in person to where they started", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    const calls = mockApi({
      "POST /api/v1/auth/google": {
        status: 200,
        body: { outcome: "signed_in", email: "ayesha.signin@example.edu", next: "/documents" },
      },
    });
    renderWithQuery(<GoogleCallback />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/documents"));
    expect(calls.filter((c) => c.path === "/api/v1/auth/google")).toHaveLength(1);
    expect(calls[0]?.body).toEqual({ code: "c1", state: "s1" });
  });

  it("never follows a return path off the site", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    mockApi({
      "POST /api/v1/auth/google": { status: 200, body: { outcome: "signed_in", next: "//evil.example" } },
    });
    renderWithQuery(<GoogleCallback />);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
  });

  it("asks a new person for the same product terms, then creates the account", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    const calls = mockApi({
      "POST /api/v1/auth/google": {
        status: 200,
        body: { outcome: "signup_required", email: "ayesha.signin@example.edu", display_name: "Ayesha Test" },
      },
      "POST /api/v1/auth/google/signup": { status: 201, body: { user_id: "u1" } },
      ...TERMS_ROUTE,
    });
    const { container } = renderWithQuery(<GoogleCallback />);
    expect(await screen.findByRole("heading", { name: "Create your account" })).toBeInTheDocument();
    expect(screen.getByText("ayesha.signin@example.edu")).toBeInTheDocument();
    expect(screen.getByLabelText("Display name")).toHaveValue("Ayesha Test");
    await screen.findByRole("region", { name: `Product terms v${TERMS.version}` });
    await expectAccessible(container);
    const create = screen.getByRole("button", { name: "Create account" });
    expect(create).toBeDisabled();
    await userEvent.click(screen.getByLabelText("I accept the product terms (required)"));
    await userEvent.click(create);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    const signup = calls.find((c) => c.path === "/api/v1/auth/google/signup");
    expect(signup?.body).toMatchObject({
      display_name: "Ayesha Test",
      accept_product_consent: true,
      product_consent_version: TERMS.version,
    });
    expect(signup?.body).not.toHaveProperty("product_consent_text");
  });

  it("links an existing account only with its password", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    let attempts = 0;
    const calls = mockApi({
      "POST /api/v1/auth/google": {
        status: 200,
        body: { outcome: "link_required", email: "ayesha.signin@example.edu" },
      },
      "POST /api/v1/auth/google/link": () => {
        attempts += 1;
        return attempts === 1
          ? { status: 401, body: { status: 401, code: "unauthenticated" } }
          : { status: 204 };
      },
    });
    const { container } = renderWithQuery(<GoogleCallback />);
    expect(await screen.findByRole("heading", { name: "Link your Google account" })).toBeInTheDocument();
    await expectAccessible(container);
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Link and sign in" }));
    expect(await screen.findByText("That password is wrong.")).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
    await userEvent.clear(screen.getByLabelText("Password"));
    await userEvent.type(screen.getByLabelText("Password"), "correct horse battery staple");
    await userEvent.click(screen.getByRole("button", { name: "Link and sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    expect(calls.filter((c) => c.path === "/api/v1/auth/google/link").at(-1)?.body).toEqual({
      password: "correct horse battery staple",
    });
  });

  it("explains a cancelled sign-in without calling the API", async () => {
    search.value = new URLSearchParams("error=access_denied&state=s1");
    const calls = mockApi({});
    const { container } = renderWithQuery(<GoogleCallback />);
    expect(await screen.findByText("You cancelled signing in with Google.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to sign in" })).toHaveAttribute("href", "/sign-in");
    expect(calls).toHaveLength(0);
    await expectAccessible(container);
  });

  it("says an expired or replayed attempt must start again", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    mockApi({
      "POST /api/v1/auth/google": {
        status: 400,
        body: { status: 400, code: "validation_failed", detail: "sign-in attempt expired" },
      },
    });
    renderWithQuery(<GoogleCallback />);
    expect(await screen.findByText(/expired or was started in another browser/)).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("says when Google's answer is refused", async () => {
    search.value = new URLSearchParams("code=c1&state=s1");
    mockApi({
      "POST /api/v1/auth/google": { status: 401, body: { status: 401, code: "unauthenticated" } },
    });
    renderWithQuery(<GoogleCallback />);
    expect(await screen.findByText("Google couldn't confirm your account. Try again.")).toBeInTheDocument();
  });
});
