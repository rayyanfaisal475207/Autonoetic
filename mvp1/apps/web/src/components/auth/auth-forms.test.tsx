import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { mockApi, renderWithQuery, router, search } from "@/test/render";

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

  it("requires the product terms and sends exactly the text shown", async () => {
    const calls = mockApi({
      "POST /api/v1/auth/register": { status: 201, body: { user_id: "u1" } },
      "POST /api/v1/auth/login": { status: 204 },
    });
    renderWithQuery(<RegisterForm />);
    await fill();
    const submit = screen.getByRole("button", { name: "Create account" });
    expect(submit).toBeDisabled();
    await userEvent.click(screen.getByLabelText("I accept the product terms (required)"));
    await userEvent.click(submit);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    const shown = screen.getByRole("region", { name: /Product terms v1.0/ }).textContent;
    expect(calls[0]?.body).toMatchObject({
      accept_product_consent: true,
      product_consent_version: "1.0",
      product_consent_text: shown,
      display_name: "Ayesha",
    });
    expect(calls.map((c) => c.path)).toEqual(["/api/v1/auth/register", "/api/v1/auth/login"]);
  });

  it("explains a taken email and a weak password", async () => {
    let reply: { status: number; body: Record<string, unknown> } = {
      status: 409,
      body: { status: 409, code: "conflict" },
    };
    mockApi({ "POST /api/v1/auth/register": () => reply });
    renderWithQuery(<RegisterForm />);
    await fill();
    await userEvent.click(screen.getByLabelText("I accept the product terms (required)"));
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("An account with this email already exists.");
    reply = { status: 422, body: { status: 422, code: "validation_failed", detail: "password is too common" } };
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("password is too common")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });
});
