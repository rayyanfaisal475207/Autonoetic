import { describe, expect, it } from "vitest";

import type { CalendarEvent, ConnectedCalendar } from "@/lib/api";
import { dayOf, describeRecurrence, syncView, timeRange } from "@/lib/calendar";
import { documentAnchor, statusView } from "@/lib/documents";
import { precheck } from "@/lib/upload";

describe("document status", () => {
  it("explains each processing state", () => {
    expect(statusView({ parse_status: "parsed", error_code: null, searchable: true }).text).toBe("Ready");
    expect(statusView({ parse_status: "parsed", error_code: "no_text", searchable: false }).text).toMatch(/can't read scanned pages/);
    expect(statusView({ parse_status: "partial", error_code: null, searchable: true }).tone).toBe("warning");
    expect(statusView({ parse_status: "failed", error_code: "parse_error", searchable: false }).text).toBe("Couldn't read this file");
    expect(statusView({ parse_status: "queued", error_code: null, searchable: false }).busy).toBe(true);
  });

  it("anchors a document in the list and pre-checks files", () => {
    expect(documentAnchor("01a20f95-16ab-76b2-9180-bb2be96a17e1")).toBe("document-01a20f95-16ab-76b2-9180-bb2be96a17e1");
    expect(precheck(new File(["x"], "notes.md"))).toMatch(/PDF, DOCX, TXT or EML/);
    expect(precheck(new File(["x"], "Notes.PDF"))).toBeNull();
    expect(precheck(new File(["x"], "vendor-quote.eml"))).toBeNull();
  });
});

describe("calendar views", () => {
  const calendar = (sync: ConnectedCalendar["sync"], selected = true): ConnectedCalendar => ({
    calendar_id: "c",
    display_name: "C",
    primary: false,
    access_role: "owner",
    time_zone: null,
    selected,
    source_id: "s",
    sync,
  });
  const sync = (state: string, error_code: string | null = null) => ({
    state,
    error_code,
    last_success_at: null,
    last_attempt_at: null,
    next_sync_at: null,
    events: 0,
  });

  it("maps sync states, including permission loss", () => {
    expect(syncView(calendar(sync("up_to_date"))).text).toBe("Up to date");
    expect(syncView(calendar(sync("connected"))).busy).toBe(true);
    expect(syncView(calendar(sync("error", "permission_lost"))).text).toMatch(/removed or unshared/);
    expect(syncView(calendar(null, false)).text).toBe("Not collected");
  });

  it("reads common RRULEs", () => {
    expect(describeRecurrence(["RRULE:FREQ=WEEKLY;COUNT=14;BYDAY=MO"])).toBe("Weekly on Mon, 14 times");
    expect(describeRecurrence(["RRULE:FREQ=DAILY"])).toBe("Daily");
    expect(describeRecurrence(["RRULE:FREQ=SECONDLY"])).toBe("Repeats");
    expect(describeRecurrence([])).toBeNull();
  });

  it("groups and formats times in the user's time zone", () => {
    const event = {
      id: "e",
      source_id: "s",
      calendar: "C",
      title: "Lecture",
      location: null,
      status: "confirmed",
      all_day: false,
      start_at: "2026-01-05T20:00:00Z",
      end_at: "2026-01-05T21:30:00Z",
      start_date: null,
      end_date: null,
      time_zone: "Asia/Karachi",
      recurrence: [],
      recurring_event_id: null,
      original_start_at: null,
      original_start_date: null,
    } satisfies CalendarEvent;
    // 20:00 UTC is already the next day in Karachi (UTC+5).
    expect(dayOf(event, "Asia/Karachi").key).toBe("2026-01-06");
    expect(dayOf(event, "UTC").key).toBe("2026-01-05");
    expect(timeRange(event, "Asia/Karachi")).toMatch(/1:00.*2:30/);
    const allDay = { ...event, all_day: true, start_at: null, end_at: null, start_date: "2026-01-23", end_date: "2026-01-24" };
    expect(dayOf(allDay, "Asia/Karachi").key).toBe("2026-01-23");
    expect(timeRange(allDay, "Asia/Karachi")).toBe("All day");
  });
});
