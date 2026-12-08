import { describe, expect, it } from "vitest";

import type { Connection } from "@/lib/api";
import { type GmailPart, gmailView, labelName, orderLabels, reauthNotice } from "@/lib/gmail";

function part(overrides: Partial<GmailPart> = {}): GmailPart {
  return {
    granted: true,
    consent: { version: "1.0", text: "t" },
    labels: [],
    source_id: "s",
    collecting: true,
    retained_data: "usable",
    attachments_enabled: false,
    messages: 3,
    excluded: 0,
    capped: false,
    sync: { state: "up_to_date", error_code: null, last_success_at: null, last_attempt_at: null, next_sync_at: null, events: 0 },
    ...overrides,
  };
}

const sync = (state: string, error_code: string | null = null) => ({ ...part().sync!, state, error_code });

describe("Gmail status", () => {
  it("puts the user's own choices first", () => {
    expect(gmailView(part({ retained_data: "delete_requested" }))).toMatchObject({ text: "Deleting", busy: true });
    expect(gmailView(part({ retained_data: "delete_requested", messages: 0 })).text).toBe("Deleted from Autonoetic");
    expect(gmailView(part({ retained_data: "excluded" })).text).toBe("Excluded");
    expect(gmailView(part({ collecting: false })).text).toBe("Not collecting");
    expect(gmailView(part({ collecting: false, source_id: null })).text).toBe("No labels chosen");
    expect(gmailView(part({ granted: false, source_id: null, collecting: false, sync: null })).text).toBe("Not connected");
  });

  it("explains expiry, a lost Gmail grant, delays and refusal", () => {
    expect(gmailView(part({ sync: sync("reauth_required") })).text).toBe("Google access expired");
    expect(gmailView(part({ granted: false, sync: sync("reauth_required") })).text).toBe("Gmail access not renewed");
    expect(gmailView(part({ sync: sync("delayed", "resync_budget") })).detail).toMatch(/at most once a day/);
    expect(gmailView(part({ sync: sync("delayed", "something_new") })).detail).toMatch(/Retrying on the next sync/);
    const refused = gmailView(part({ sync: sync("error", "permission_lost") }));
    expect([refused.text, refused.tone]).toEqual(["Gmail refused access", "bad"]);
    expect(gmailView(part({ sync: sync("connected") }))).toMatchObject({ text: "First sync pending", busy: true });
    expect(gmailView(part())).toMatchObject({ text: "Up to date", busy: false });
  });
});

describe("Testing-mode expiry notice", () => {
  const now = new Date("2026-12-10T09:00:00Z");
  const connection = (status: string, by: string | null, from: string | null) =>
    ({ status, reauth_by: by, reauth_warn_from: from }) as unknown as Connection;

  it("shows from the warning time until expiry, only while connected", () => {
    expect(reauthNotice(connection("connected", "2026-12-11T08:00:00Z", "2026-12-10T08:00:00Z"), now)).toEqual({
      by: new Date("2026-12-11T08:00:00Z"),
    });
    expect(reauthNotice(connection("connected", "2026-12-12T08:00:00Z", "2026-12-11T08:00:00Z"), now)).toBeNull();
    expect(reauthNotice(connection("reauth_required", "2026-12-10T08:00:00Z", "2026-12-09T08:00:00Z"), now)).toBeNull();
    expect(reauthNotice(connection("connected", null, null), now)).toBeNull(); // not Testing mode
  });
});

describe("labels", () => {
  it("orders the recommended label first and names system labels", () => {
    const labels = [
      { label_id: "INBOX", name: "INBOX", type: "system", selected: false, recommended: false },
      { label_id: "Label_2", name: "Zeta", type: "user", selected: false, recommended: false },
      { label_id: "Label_1", name: "Autonoetic", type: "user", selected: false, recommended: true },
    ];
    expect(orderLabels(labels).map((l) => l.label_id)).toEqual(["Label_1", "Label_2", "INBOX"]);
    expect(labelName(labels[0]!)).toBe("Inbox");
    expect(labelName(labels[1]!)).toBe("Zeta");
  });
});
