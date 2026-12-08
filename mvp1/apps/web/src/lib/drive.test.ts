import { beforeEach, describe, expect, it } from "vitest";

import { clearReturn, type DriveFile, driveFileView, fileType, pickedDocs, PickerError, reasonText, rememberReturn, returnTarget } from "@/lib/drive";

function file(overrides: Partial<DriveFile> = {}): DriveFile {
  return {
    source_id: "s",
    file_id: "f",
    name: "F",
    mime_type: "text/plain",
    status: "fetched",
    reason: null,
    trashed: false,
    deleted_at_provider: false,
    authority_tag: "normal",
    selected: true,
    retained_data: "usable",
    versions: 1,
    sync: { state: "up_to_date", error_code: null, last_success_at: null, last_attempt_at: null, next_sync_at: null, events: 0 },
    ...overrides,
  };
}

describe("Drive file status", () => {
  it("puts the user's own choices before what Drive reports", () => {
    expect(driveFileView(file({ retained_data: "delete_requested", trashed: true })).text).toBe("Deleting");
    expect(driveFileView(file({ retained_data: "delete_requested", versions: 0 })).text).toBe("Deleted from Autonoetic");
    expect(driveFileView(file({ retained_data: "excluded", selected: false })).text).toBe("Excluded");
    expect(driveFileView(file({ selected: false })).text).toBe("Not collected");
  });

  it("shows lost access, trash and removal, too large and unsupported, each with a reason", () => {
    const lost = driveFileView(file({ sync: { ...file().sync, state: "error", error_code: "permission_lost" } }));
    expect([lost.text, lost.tone]).toEqual(["Can't open this file", "bad"]);
    expect(driveFileView(file({ trashed: true, deleted_at_provider: true })).text).toBe("In Drive's trash");
    expect(driveFileView(file({ deleted_at_provider: true })).text).toBe("Gone from Drive");
    const big = driveFileView(file({ status: "too_large", reason: "download_over_10mb" }));
    expect([big.text, big.detail]).toEqual(["Too large", expect.stringMatching(/over 10 MB/)]);
    expect(driveFileView(file({ status: "unsupported", reason: "ocr_not_enabled" })).detail).toMatch(/scanned PDF/);
    expect(reasonText({ status: "too_large", reason: "something_new" })).toBe("Too large to read.");
    expect(reasonText({ status: "fetched", reason: null })).toBeNull();
  });

  it("follows a first read and a running sync", () => {
    expect(driveFileView(file({ status: "pending", sync: { ...file().sync, state: "connected" } }))).toMatchObject({ text: "Reading", busy: true });
    expect(driveFileView(file({ sync: { ...file().sync, state: "syncing" } }))).toMatchObject({ text: "Syncing", busy: true });
    expect(driveFileView(file())).toMatchObject({ text: "Up to date", busy: false });
    expect(driveFileView(file({ sync: { ...file().sync, state: "delayed" } })).tone).toBe("warning");
  });

  it("names file types", () => {
    expect(fileType("application/vnd.google-apps.spreadsheet")).toBe("Google Sheet");
    expect(fileType("application/vnd.google-apps.form")).toBe("Google file");
    expect(fileType(null)).toBeNull();
  });
});

describe("Picker answers", () => {
  it("takes only well-formed file IDs, once each", () => {
    expect(
      pickedDocs({ action: "picked", docs: [{ id: "a1", name: "A" }, { id: "a1" }, { id: "a b" }, { id: 7 }, null, { id: "x".repeat(129) }] }),
    ).toEqual([{ id: "a1", name: "A" }]);
    expect(pickedDocs({ action: "cancel" })).toBeNull();
  });

  it("refuses anything else", () => {
    expect(() => pickedDocs("picked")).toThrow(PickerError);
    expect(() => pickedDocs({ action: "error" })).toThrow(PickerError);
    expect(() => pickedDocs({ action: "picked" })).toThrow(PickerError);
  });
});

describe("OAuth return", () => {
  beforeEach(() => window.sessionStorage.clear());

  it("sends a Google return back to Connections only when Connections asked for it", () => {
    const params = new URLSearchParams("account_id=acc1");
    expect(returnTarget(params)).toBeNull();
    rememberReturn();
    expect(returnTarget(new URLSearchParams())).toBeNull(); // not a return from Google
    expect(returnTarget(params)).toBe("/connections?account_id=acc1");
    expect(returnTarget(params)).toBe("/connections?account_id=acc1"); // a pure read
    clearReturn();
    expect(returnTarget(params)).toBeNull();
    window.sessionStorage.setItem("autonoetic.oauth-return", "https://evil.example/");
    expect(returnTarget(params)).toBeNull(); // only our own screen
  });
});
