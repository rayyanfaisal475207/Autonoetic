import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { mockApi, renderWithQuery, router, search } from "@/test/render";
import { TERMS, TERMS_ROUTE } from "@/test/terms";

import { RegisterForm } from "./register-form";
import { SignInForm, safeNext } from "./sign-in-form";

beforeEach(() => {
  router.replace.mockReset();
  search.value = new URLSearchParams();
});

describe("SignInForm", () => {
  it("signs in and returns to the page the user came from", async () => {
    search.value = new URLSearchParams("next=/documents");
    const calls = mockApi({ "POST /api/v1/auth/login": { status: 204 } });
    renderWithQuery(<SignInForm />);
    await userEvent.type(await screen.findByLabelText("Email"), "a@example.edu");
    await userEvent.type(screen.getByLabelText("Password"), "correct horse battery staple");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/documents"));
    expect(calls[0]).toMatchObject({
      method: "POST",
      body: { email: "a@example.edu", password: "correct horse battery staple" },
    });
    expect(calls[0]?.idempotencyKey).toBeTruthy();
  });

  it("shows one message for any failed sign-in", async () => {
    mockApi({ "POST /api/v1/auth/login": { status: 401, body: { status: 401, code: "unauthenticated" } } });
    renderWithQuery(<SignInForm />);
    await userEvent.type(await screen.findByLabelText("Email"), "a@example.edu");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is wrong.");
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("never follows a redirect off the site", () => {
    expect(safeNext("/sources")).toBe("/sources");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("/\\evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext(null)).toBe("/");
  });
});

describe("RegisterForm", () => {
  async function fill() {
    await userEvent.type(screen.getByLabelText("Display name"), "Ayesha");
    await userEvent.type(screen.getByLabelText("Email"), "ayesha@example.edu");
    await userEvent.type(screen.getByLabelText("Password"), "a long enough passphrase");
  }

  it("shows the server's terms, requires them and sends only their version", async () => {
    const calls = mockApi({
      ...TERMS_ROUTE,
      "POST /api/v1/auth/register": { status: 201, body: { user_id: "u1" } },
      "POST /api/v1/auth/login": { status: 204 },
    });
    renderWithQuery(<RegisterForm />);
    await fill();
    const shown = await screen.findByRole("region", { name: `Product terms v${TERMS.version}` });
    expect(shown).toHaveTextContent("never changes your calendars");
    const submit = screen.getByRole("button", { name: "Create account" });
    expect(submit).toBeDisabled();
    await userEvent.click(screen.getByLabelText("I accept the product terms (required)"));
    await userEvent.click(submit);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    const sent = calls.find((c) => c.path === "/api/v1/auth/register")?.body as Record<string, unknown>;
    expect(sent).toMatchObject({ accept_product_consent: true, product_consent_version: TERMS.version, display_name: "Ayesha" });
    expect(sent).not.toHaveProperty("product_consent_text"); // the server records its own text
    expect(calls.map((c) => c.path)).toEqual(["/api/v1/terms/product", "/api/v1/auth/register", "/api/v1/auth/login"]);
    expect(screen.getByText(/Common passwords, and common passwords with a few characters added, are refused/)).toBeInTheDocument();
    expect(screen.queryByText(/breached/)).not.toBeInTheDocument();
  });

  it("shows new terms when they changed while the page was open", async () => {
    let terms = TERMS;
    mockApi({
      "GET /api/v1/terms/product": () => ({ status: 200, body: terms }),
      "POST /api/v1/auth/register": () => {
        terms = { version: "1.1", text: "Updated terms." };
        return { status: 412, body: { status: 412, code: "precondition_failed", detail: "no longer current" } };
      },
    });
    renderWithQuery(<RegisterForm />);
    await fill();
    await userEvent.click(await screen.findByLabelText("I accept the product terms (required)"));
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The product terms changed");
    expect(await screen.findByRole("region", { name: "Product terms v1.1" })).toHaveTextContent("Updated terms.");
    expect(screen.getByLabelText("I accept the product terms (required)")).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Create account" })).toBeDisabled();
  });

  it("explains a taken email and a weak password", async () => {
    let reply: { status: number; body: Record<string, unknown> } = {
      status: 409,
      body: { status: 409, code: "conflict" },
    };
    mockApi({ ...TERMS_ROUTE, "POST /api/v1/auth/register": () => reply });
    renderWithQuery(<RegisterForm />);
    await fill();
    await screen.findByRole("region", { name: `Product terms v${TERMS.version}` });
    await userEvent.click(screen.getByLabelText("I accept the product terms (required)"));
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("An account with this email already exists.");
    reply = { status: 422, body: { status: 422, code: "validation_failed", detail: "password is too common" } };
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Password is too common.")).toBeInTheDocument(); // read as a sentence
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });
});
