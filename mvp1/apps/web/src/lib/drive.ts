import type { components } from "@autonoetic/api-client";

import { relative, type Tone } from "@/lib/calendar";

export type DriveFile = components["schemas"]["DriveFileOut"];
export type PickerConfig = components["schemas"]["PickerConfigOut"];
export type AuthorityTag = components["schemas"]["AuthorityTag"];
export type DriveDisconnectChoice = components["schemas"]["DisconnectChoiceIn"];

/** Same rule as the API (``FILE_ID_PATTERN``): anything else from a Picker is ignored. */
const FILE_ID = /^[A-Za-z0-9_-]{1,128}$/;

// --- what the screen shows per picked file -------------------------------------------------------

const TYPES: Record<string, string> = {
  "application/vnd.google-apps.document": "Google Doc",
  "application/vnd.google-apps.spreadsheet": "Google Sheet",
  "application/pdf": "PDF",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word document",
  "text/plain": "Text file",
};

export function fileType(mime: string | null | undefined): string | null {
  if (!mime) return null;
  return TYPES[mime] ?? (mime.startsWith("application/vnd.google-apps.") ? "Google file" : "File");
}

/** Why a file has no readable content (``DriveFileOut.reason``), in the user's words. */
const REASONS: Record<string, string> = {
  export_over_10mb:
    "Too large: Google exports at most 10 MB of a Google Doc or Sheet. Split it into smaller files, or upload a shorter copy on Documents.",
  download_over_10mb: "Too large: Drive files over 10 MB aren't fetched. Upload a smaller copy on Documents instead.",
  payload_too_large: "Too large to read.",
  unsupported_google_type: "Only Google Docs and Sheets can be read. Slides, Forms and other Google files aren't supported.",
  unsupported_type: "This file type can't be read. Pick a Google Doc or Sheet, a PDF, a Word (.docx) or a text file.",
  unsupported_media_type: "This file type can't be read. Pick a Google Doc or Sheet, a PDF, a Word (.docx) or a text file.",
  ocr_not_enabled: "This looks like a scanned PDF. Reading scans (OCR) isn't enabled yet.",
  validation_failed: "The file couldn't be read: it's empty, damaged, password-protected or unsafe to open.",
};

export function reasonText(file: Pick<DriveFile, "status" | "reason">): string | null {
  if (file.status !== "too_large" && file.status !== "unsupported") return null;
  if (file.reason && REASONS[file.reason]) return REASONS[file.reason] ?? null;
  return file.status === "too_large" ? "Too large to read." : "This file can't be read.";
}

export interface DriveFileView {
  text: string;
  tone: Tone;
  /** The first fetch or a deletion is still running: the screen follows it. */
  busy: boolean;
  /** A sentence saying why, and what the user can do. */
  detail: string | null;
}

/** One picked file's state as the API reports it. Order matters: the user's own choices first. */
export function driveFileView(file: DriveFile): DriveFileView {
  const sync = file.sync;
  if (file.retained_data === "delete_requested" || file.retained_data === "deleted") {
    return file.versions > 0
      ? { text: "Deleting", tone: "neutral", busy: true, detail: "Removing every copy from Autonoetic, and checking that none is left." }
      : { text: "Deleted from Autonoetic", tone: "neutral", busy: false, detail: "Your file in Google Drive is untouched. Pick it again to collect it afresh." };
  }
  if (file.retained_data === "excluded") {
    return { text: "Excluded", tone: "neutral", busy: false, detail: "Kept, but never used. Pick it again to use it." };
  }
  if (!file.selected) {
    return { text: "Not collected", tone: "neutral", busy: false, detail: "Collection stopped. What was read is still used. Pick it again to follow changes." };
  }
  if (sync.state === "reauth_required") {
    return { text: "Google access expired", tone: "warning", busy: false, detail: "Reconnect the Google account to continue." };
  }
  if (sync.state === "error" && sync.error_code === "permission_lost") {
    return {
      text: "Can't open this file",
      tone: "bad",
      busy: false,
      detail: "It was deleted, unshared, or your access was removed. If you can still open it in Drive, pick it again.",
    };
  }
  if (file.trashed) {
    return { text: "In Drive's trash", tone: "warning", busy: false, detail: "Not used while it's in the trash. Restore it in Drive and it comes back." };
  }
  if (file.deleted_at_provider) {
    return { text: "Gone from Drive", tone: "warning", busy: false, detail: "Deleted or no longer shared with you, so it isn't used. If it comes back, it's read again." };
  }
  if (file.status === "too_large") return { text: "Too large", tone: "bad", busy: false, detail: reasonText(file) };
  if (file.status === "unsupported") return { text: "Can't read this file", tone: "bad", busy: false, detail: reasonText(file) };
  if (sync.state === "error") return { text: "Sync failed", tone: "bad", busy: false, detail: "Autonoetic tries again at the next sync. If this keeps happening, disconnect and connect again." };
  if (sync.state === "delayed") {
    return { text: "Delayed", tone: "warning", busy: false, detail: "Google didn't answer in time. Retrying on the next sync." };
  }
  if (file.status === "pending" || sync.state === "connected" || sync.state === "syncing") {
    return { text: file.status === "pending" ? "Reading" : "Syncing", tone: "neutral", busy: true, detail: null };
  }
  return { text: "Up to date", tone: "good", busy: false, detail: null };
}

/** "2 versions · synced 3 minutes ago · next in 12 minutes". */
export function syncLine(file: DriveFile, now: Date = new Date()): string {
  const parts = [`${file.versions} version${file.versions === 1 ? "" : "s"}`];
  const synced = relative(file.sync.last_success_at, now);
  if (synced) parts.push(`synced ${synced}`);
  const next = relative(file.sync.next_sync_at, now);
  if (next && file.selected) parts.push(`next check ${next}`);
  return parts.join(" · ");
}

// --- the Picker ----------------------------------------------------------------------------------

export interface PickedDoc {
  id: string;
  name: string | null;
}

export class PickerError extends Error {
  constructor(
    readonly code: "unavailable" | "popup_blocked" | "failed",
    message: string,
  ) {
    super(message);
  }
}

/**
 * The Picker's callback object (`{action, docs}`, Google's and the mock stub's alike). Only
 * the file IDs are trusted, and only in the API's format; the API reads everything else from
 * Drive. ``null``: the user cancelled.
 */
export function pickedDocs(data: unknown): PickedDoc[] | null {
  if (typeof data !== "object" || data === null) throw new PickerError("failed", "The file picker sent an unexpected answer.");
  const { action, docs } = data as { action?: unknown; docs?: unknown };
  if (action === "cancel") return null;
  if (action !== "picked" || !Array.isArray(docs)) throw new PickerError("failed", "The file picker didn't return any files.");
  const out: PickedDoc[] = [];
  for (const doc of docs as unknown[]) {
    if (typeof doc !== "object" || doc === null) continue;
    const { id, name } = doc as { id?: unknown; name?: unknown };
    if (typeof id === "string" && FILE_ID.test(id) && !out.some((d) => d.id === id)) {
      out.push({ id, name: typeof name === "string" ? name : null });
    }
  }
  return out;
}

/** Opens the Picker the server configured and resolves with the picked files (``null``: cancelled). */
export function openPicker(config: PickerConfig, loginHint?: string | null): Promise<PickedDoc[] | null> {
  if (config.picker_url) return openStubPicker(config.picker_url);
  if (config.developer_key && config.app_id && config.client_id) return openGooglePicker(config, loginHint);
  return Promise.reject(new PickerError("unavailable", "The Google file picker isn't set up on this server yet."));
}

const CLOSED_POLL_MS = 400;

/**
 * Development and CI: the mock Picker stub (tools/mock-providers, F11) in a popup. It posts the
 * callback object to its opener at our origin only; we accept it only from the stub's origin
 * and from the popup we opened. Needs COOP ``same-origin-allow-popups`` (security-headers.ts).
 */
function openStubPicker(pickerUrl: string): Promise<PickedDoc[] | null> {
  const url = new URL(pickerUrl);
  url.searchParams.set("origin", window.location.origin);
  const popup = window.open(url.toString(), "autonoetic-drive-picker", "popup,width=720,height=640");
  if (!popup) {
    return Promise.reject(new PickerError("popup_blocked", "The file picker window was blocked. Allow pop-ups for this site and try again."));
  }
  return new Promise((resolve, reject) => {
    let closedSince = 0;
    const finish = () => {
      window.removeEventListener("message", onMessage);
      window.clearInterval(timer);
    };
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== url.origin || event.source !== popup) return;
      finish();
      try {
        resolve(pickedDocs(event.data));
      } catch (error) {
        reject(error);
      }
    };
    // Closed without an answer: cancelled. One extra tick lets a last message arrive first.
    const timer = window.setInterval(() => {
      if (!popup.closed) return;
      if (closedSince++ === 0) return;
      finish();
      resolve(null);
    }, CLOSED_POLL_MS);
    window.addEventListener("message", onMessage);
  });
}

// Google's Picker (https://developers.google.com/workspace/drive/picker/guides/web-picker): the
// Picker library (apis.google.com/js/api.js, gapi.load("picker")) and a short-lived browser
// token for drive.file from Google Identity Services (accounts.google.com/gsi/client). The
// stored server tokens never reach the browser. Verified against Google at the staging proof.

interface GoogleTokenResponse {
  access_token?: string;
  error?: string;
}
interface GoogleGlobals {
  gapi?: { load: (name: string, callback: () => void) => void };
  google?: {
    accounts: {
      oauth2: {
        initTokenClient: (config: {
          client_id: string;
          scope: string;
          login_hint?: string;
          callback: (response: GoogleTokenResponse) => void;
          error_callback?: (error: { type?: string }) => void;
        }) => { requestAccessToken: (options?: { prompt?: string }) => void };
      };
    };
    picker: {
      PickerBuilder: new () => GooglePickerBuilder;
      ViewId: { DOCS: string };
      Feature: { MULTISELECT_ENABLED: string };
      Action: { PICKED: string; CANCEL: string };
    };
  };
}
interface GooglePickerBuilder {
  addView(view: string): GooglePickerBuilder;
  enableFeature(feature: string): GooglePickerBuilder;
  setOAuthToken(token: string): GooglePickerBuilder;
  setDeveloperKey(key: string): GooglePickerBuilder;
  setAppId(appId: string): GooglePickerBuilder;
  setCallback(callback: (data: unknown) => void): GooglePickerBuilder;
  build(): { setVisible(visible: boolean): void };
}

const scripts = new Map<string, Promise<void>>();

function loadScript(src: string): Promise<void> {
  let loading = scripts.get(src);
  if (!loading) {
    loading = new Promise<void>((resolve, reject) => {
      const script = document.createElement("script");
      script.src = src;
      script.async = true;
      script.onload = () => resolve();
      script.onerror = () => {
        scripts.delete(src);
        reject(new PickerError("failed", "Google's file picker couldn't load. Check your connection and try again."));
      };
      document.head.append(script);
    });
    scripts.set(src, loading);
  }
  return loading;
}

async function openGooglePicker(config: PickerConfig, loginHint?: string | null): Promise<PickedDoc[] | null> {
  await Promise.all([loadScript("https://apis.google.com/js/api.js"), loadScript("https://accounts.google.com/gsi/client")]);
  const g = window as unknown as GoogleGlobals;
  const gapi = g.gapi;
  if (!gapi) throw new PickerError("failed", "Google's file picker couldn't load.");
  await new Promise<void>((resolve) => gapi.load("picker", resolve));
  const google = g.google;
  if (!google) throw new PickerError("failed", "Google's file picker couldn't load.");

  const token = await new Promise<string | null>((resolve, reject) => {
    const client = google.accounts.oauth2.initTokenClient({
      client_id: config.client_id ?? "",
      scope: config.scope,
      ...(loginHint ? { login_hint: loginHint } : {}),
      callback: (response) =>
        response.access_token ? resolve(response.access_token) : reject(new PickerError("failed", "Google didn't allow Drive access.")),
      error_callback: (error) => (error.type === "popup_closed" ? resolve(null) : reject(new PickerError("popup_blocked", "Google's sign-in window was blocked or failed. Allow pop-ups for this site and try again."))),
    });
    client.requestAccessToken({ prompt: "" });
  });
  if (token === null) return null;

  return new Promise((resolve, reject) => {
    const picker = new google.picker.PickerBuilder()
      .addView(google.picker.ViewId.DOCS)
      .enableFeature(google.picker.Feature.MULTISELECT_ENABLED)
      .setOAuthToken(token)
      .setDeveloperKey(config.developer_key ?? "")
      .setAppId(config.app_id ?? "")
      .setCallback((data) => {
        const action = (data as { action?: string }).action;
        if (action !== google.picker.Action.PICKED && action !== google.picker.Action.CANCEL) return; // "loaded"
        try {
          resolve(pickedDocs(data));
        } catch (error) {
          reject(error);
        }
      })
      .build();
    picker.setVisible(true);
  });
}

// --- coming back from Google's consent screen ----------------------------------------------------

/**
 * The API's OAuth callback returns to one fixed page (``connections_return_url``, the Calendar
 * screen). Before sending the browser to Google for Drive, the Connections screen notes that it
 * wants the user back; the Calendar screen then forwards the result there.
 */
const RETURN_KEY = "autonoetic.oauth-return";
export const CONNECTIONS_PATH = "/connections";

export function rememberReturn(path: string = CONNECTIONS_PATH): void {
  try {
    window.sessionStorage.setItem(RETURN_KEY, path);
  } catch {
    // Storage disabled: the user lands on Calendar and can open Connections from the menu.
  }
}

/** Where an OAuth return with these query parameters should go instead, if anywhere (a pure
 * read: render may call it twice; ``clearReturn`` once the browser is sent on). */
export function returnTarget(params: URLSearchParams): string | null {
  if (typeof window === "undefined" || (!params.has("account_id") && !params.has("error"))) return null;
  let path: string | null = null;
  try {
    path = window.sessionStorage.getItem(RETURN_KEY);
  } catch {
    return null;
  }
  return path === CONNECTIONS_PATH ? `${path}?${params.toString()}` : null;
}

export function clearReturn(): void {
  try {
    window.sessionStorage.removeItem(RETURN_KEY);
  } catch {
    // nothing stored
  }
}
