import { describe, expect, it } from "vitest";

import { contactsBusy, contactsCounts, type ContactsPart, contactsView } from "@/lib/contacts";

function part(overrides: Partial<ContactsPart> = {}): ContactsPart {
  return {
    granted: true,
    consent: { version: "1.0", text: "t" },
    collecting: true,
    source_id: "s-contacts",
    retained_data: "usable",
    contacts: 4,
    people: 3,
    sync: { state: "up_to_date", error_code: null, last_success_at: null, last_attempt_at: null, next_sync_at: null, events: 0 },
    ...overrides,
  };
}

const sync = (state: string, error_code: string | null = null) => ({ ...part().sync!, state, error_code });

describe("Google Contacts status", () => {
  it("shows nothing before collection and puts the user's own choices first", () => {
    expect(contactsView(part({ source_id: null, collecting: false, retained_data: null, sync: null }))).toBeNull();
    expect(contactsView(part({ retained_data: "delete_requested" }))).toMatchObject({ text: "Deleting", busy: true });
    expect(contactsView(part({ retained_data: "deleted", contacts: 0 }))?.text).toBe("Deleted from Autonoetic");
    expect(contactsView(part({ retained_data: "excluded", collecting: false }))?.text).toBe("Excluded");
    expect(contactsView(part({ collecting: false }))?.text).toBe("Not collecting");
  });

  it("follows a first sync and explains delays, expiry and refusal", () => {
    expect(contactsView(part({ sync: null }))).toMatchObject({ text: "First sync pending", busy: true });
    expect(contactsView(part({ sync: sync("syncing") }))?.busy).toBe(true);
    expect(contactsView(part())?.text).toBe("Up to date");
    expect(contactsView(part({ sync: sync("delayed", "cursor_invalid") }))?.detail).toMatch(/all your contacts again/);
    expect(contactsView(part({ sync: sync("delayed", "something_new") }))?.detail).toMatch(/Retrying on the next sync/);
    expect(contactsView(part({ sync: sync("reauth_required") }))?.tone).toBe("warning");
    expect(contactsView(part({ sync: sync("error", "permission_lost") }))).toMatchObject({
      text: "Google Contacts refused access",
      tone: "bad",
    });
  });

  it("counts contacts and people with the sync times", () => {
    const now = new Date("2026-12-27T10:00:00Z");
    const timed = part({
      sync: { ...sync("up_to_date"), last_success_at: "2026-12-27T09:57:00Z", next_sync_at: "2026-12-27T10:12:00Z" },
    });
    expect(contactsCounts(timed, now)).toBe("4 contacts · 3 people · synced 3 minutes ago · next check in 12 minutes");
    expect(contactsCounts(part({ contacts: 1, people: 1, collecting: false, sync: null }), now)).toBe("1 contact · 1 person");
  });

  it("knows when the screen should follow", () => {
    expect(contactsBusy(part())).toBe(false);
    expect(contactsBusy(part({ sync: null }))).toBe(true);
    expect(contactsBusy(part({ source_id: null, collecting: false, sync: null }))).toBe(false);
  });
});
