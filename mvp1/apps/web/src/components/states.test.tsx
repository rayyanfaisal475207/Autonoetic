import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OfflineBanner } from "@/components/offline-banner";
import { PanelError, Pending } from "@/components/panel-state";
import { ApiError, NetworkError } from "@/lib/api";

afterEach(() => {
  vi.useRealTimers();
});

describe("Pending", () => {
  it("says what is happening once loading passes 10 seconds", () => {
    vi.useFakeTimers();
    render(<Pending label="Parsing" slowMessage="Still parsing: large PDFs can take a minute." />);
    expect(screen.getByRole("status")).toHaveTextContent("Parsing…");
    act(() => {
      vi.advanceTimersByTime(10_000);
    });
    expect(screen.getByRole("status")).toHaveTextContent("Still parsing: large PDFs can take a minute.");
  });
});

describe("PanelError", () => {
  it("explains the error and retries", async () => {
    const retry = vi.fn();
    render(<PanelError error={new NetworkError(new TypeError("offline"))} onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Can't reach Autonoetic");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("uses the API's code, not raw server text, for server errors", () => {
    render(<PanelError error={new ApiError(500, { status: 500, code: "internal_error", detail: "Traceback…" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong on our side");
    expect(screen.getByRole("alert")).not.toHaveTextContent("Traceback");
  });

  it("points to the deletion controls while the terms are withdrawn (REQ-4.1-10)", () => {
    render(<PanelError error={new ApiError(403, { status: 403, code: "consent_required" })} />);
    expect(screen.getByRole("link", { name: "delete documents, sources or single items" })).toHaveAttribute("href", "/settings#data");
    expect(screen.getByRole("link", { name: "Review the terms" })).toHaveAttribute("href", "/settings#consents");
  });

  it("treats withdrawn consent as a state, not a failure", () => {
    render(<PanelError error={new ApiError(403, { status: 403, code: "consent_required" })} onRetry={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Not available while the product terms are withdrawn");
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});

describe("OfflineBanner", () => {
  it("appears while the browser is offline", () => {
    const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
    render(<OfflineBanner />);
    expect(screen.queryByRole("status")).toBeNull();
    online.mockReturnValue(false);
    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(screen.getByRole("status")).toHaveTextContent("You're offline");
    online.mockReturnValue(true);
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(screen.queryByRole("status")).toBeNull();
  });
});
