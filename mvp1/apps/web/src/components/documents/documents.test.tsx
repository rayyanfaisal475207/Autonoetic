import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Deletion, DocumentSummary } from "@/lib/api";
import { mockApi, renderWithQuery } from "@/test/render";

import { DocumentsView } from "./documents-view";

const ID = "01a20f95-16ab-76b2-9180-bb2be96a17e1";

function doc(overrides: Partial<DocumentSummary["current_version"]> = {}, title = "CS-401 syllabus.pdf"): DocumentSummary {
  return {
    id: ID,
    title,
    status: "active",
    current_version: {
      id: "v2",
      version_no: 2,
      parse_status: "parsed",
      error_code: null,
      page_count: 14,
      searchable: true,
      mime: "application/pdf",
      original_filename: title,
      size_bytes: 210_000,
      created_at: "2026-11-25T08:00:00Z",
      ...overrides,
    },
  };
}

const UPLOADED = {
  item_id: ID, version_id: "v1", version_no: 1, sha256: "a", size_bytes: 3, mime: "text/plain",
  page_count: null, parse_status: "queued", reupload_after_delete: false, duplicate_of: null,
};

/** uploadDocument uses fetch directly (multipart); record what it sends. */
function stubUpload(replies: { status: number; body: unknown }[]) {
  const sent: { url: string; form: FormData; key: string | null }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      sent.push({ url, form: init.body as FormData, key: new Headers(init.headers).get("Idempotency-Key") });
      const reply = replies.shift() ?? { status: 500, body: { status: 500, code: "internal_error" } };
      return new Response(JSON.stringify(reply.body), { status: reply.status, headers: { "content-type": "application/json" } });
    }),
  );
  return sent;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("DocumentsView", () => {
  it("lists documents with their processing state", async () => {
    mockApi({
      "GET /api/v1/documents": {
        status: 200,
        body: [doc(), { ...doc({ parse_status: "parsed", searchable: false, error_code: "no_text" }, "scan.pdf"), id: "x2" }],
      },
      "GET /api/v1/deletions": { status: 200, body: [] },
    });
    renderWithQuery(<DocumentsView />);
    const row = (await screen.findByText("CS-401 syllabus.pdf")).closest("li") as HTMLElement;
    expect(within(row).getByText("Ready")).toBeInTheDocument();
    expect(within(row).getByText(/v2 · 14 pages/)).toBeInTheDocument();
    expect(screen.getByText(/No text found/)).toBeInTheDocument();
  });

  it("uploads a file, and asks before uploading a previously deleted one again", async () => {
    mockApi({ "GET /api/v1/documents": { status: 200, body: [] }, "GET /api/v1/deletions": { status: 200, body: [] } });
    const sent = stubUpload([
      { status: 409, body: { status: 409, code: "previously_deleted", detail: "deleted before" } },
      { status: 201, body: { item_id: ID, version_id: "v1", version_no: 1, sha256: "a", size_bytes: 3, mime: "text/plain", page_count: null, parse_status: "queued", reupload_after_delete: true } },
    ]);
    renderWithQuery(<DocumentsView />);
    await screen.findByText(/No documents yet/);
    await userEvent.upload(screen.getByLabelText("Upload a document"), new File(["abc"], "notes.txt", { type: "text/plain" }));
    expect(await screen.findByText("You deleted this file before")).toBeInTheDocument();
    expect(sent[0]?.url).toBe("/api/v1/documents");
    expect(sent[0]?.form.get("confirm_reupload")).toBeNull();
    expect(sent[0]?.key).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Upload again" }));
    expect(await screen.findByText(/Uploaded “notes.txt”/)).toBeInTheDocument();
    expect(sent[1]?.form.get("confirm_reupload")).toBe("true");
    expect((sent[1]?.form.get("file") as File).name).toBe("notes.txt");
  });

  it("links to the existing document for a duplicate and refuses unsupported files locally", async () => {
    mockApi({ "GET /api/v1/documents": { status: 200, body: [doc()] }, "GET /api/v1/deletions": { status: 200, body: [] } });
    const sent = stubUpload([{ status: 200, body: { ...UPLOADED, duplicate_of: ID } }]);
    renderWithQuery(<DocumentsView />);
    await screen.findByText("CS-401 syllabus.pdf");
    await userEvent.upload(screen.getByLabelText("Upload a document"), new File(["%PDF"], "copy.pdf", { type: "application/pdf" }));
    expect(await screen.findByText(/Already uploaded\. Nothing was added\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to “CS-401 syllabus.pdf”" })).toHaveAttribute("href", `#document-${ID}`);
    expect(document.getElementById(`document-${ID}`)).toHaveAccessibleName("CS-401 syllabus.pdf");
    await userEvent.upload(screen.getByLabelText("Upload a document"), new File(["x"], "image.png", { type: "image/png" }), { applyAccept: false });
    expect(await screen.findByText("Upload a PDF, DOCX or TXT file.")).toBeInTheDocument();
    expect(sent).toHaveLength(1);
  });

  it("deletes after confirming and shows verification, never 'done' before it", async () => {
    let docs = [doc()];
    let deletion: Deletion = {
      id: "d1",
      scope: "item",
      target: ID,
      status: "pending",
      requested_at: "2026-11-25T09:00:00Z",
      verified_at: null,
      residue: {},
      tasks: [],
    };
    const calls = mockApi({
      "GET /api/v1/documents": () => ({ status: 200, body: docs }),
      "GET /api/v1/deletions": () => ({ status: 200, body: docs.length ? [] : [deletion] }),
      [`DELETE /api/v1/documents/${ID}`]: () => {
        docs = [];
        return { status: 202, body: { deletion_request_id: "d1", status: "pending" } };
      },
    });
    renderWithQuery(<DocumentsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete CS-401 syllabus.pdf" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("can't be undone");
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Deleting…")).toBeInTheDocument();
    expect(screen.getByText("CS-401 syllabus.pdf")).toBeInTheDocument(); // the title, now in the deletions list
    deletion = { ...deletion, status: "completed", verified_at: "2026-11-25T09:00:02Z", tasks: [
      { store: "chroma", status: "done", removed: 1, attempts: 1, verified: true },
      { store: "object", status: "done", removed: 1, attempts: 1, verified: true },
      { store: "postgres", status: "done", removed: 5, attempts: 1, verified: true },
    ] };
    expect(await screen.findByText("Deleted and verified", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText(/chroma ✓ · object ✓ · postgres ✓/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });

  it("shows version history on demand", async () => {
    mockApi({
      "GET /api/v1/documents": { status: 200, body: [doc()] },
      "GET /api/v1/deletions": { status: 200, body: [] },
      [`GET /api/v1/documents/${ID}`]: {
        status: 200,
        body: {
          ...doc(),
          versions: [doc().current_version, { ...doc().current_version, id: "v1", version_no: 1, original_filename: "syllabus-old.pdf" }],
        },
      },
    });
    renderWithQuery(<DocumentsView />);
    await userEvent.click(await screen.findByRole("button", { name: "Versions of CS-401 syllabus.pdf" }));
    const history = await screen.findByRole("list", { name: "Version history" });
    await waitFor(() => expect(within(history).getAllByRole("listitem")).toHaveLength(2));
    expect(within(history).getByText("Current")).toBeInTheDocument();
    expect(within(history).getByText(/syllabus-old.pdf/)).toBeInTheDocument();
  });
});
