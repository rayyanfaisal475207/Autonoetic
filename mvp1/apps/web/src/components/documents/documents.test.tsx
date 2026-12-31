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
    await userEvent.upload(screen.getByLabelText("Upload documents"), new File(["abc"], "notes.txt", { type: "text/plain" }));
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
    await userEvent.upload(screen.getByLabelText("Upload documents"), new File(["%PDF"], "copy.pdf", { type: "application/pdf" }));
    expect(await screen.findByText(/Already uploaded\. Nothing was added\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to “CS-401 syllabus.pdf”" })).toHaveAttribute("href", `#document-${ID}`);
    expect(document.getElementById(`document-${ID}`)).toHaveAccessibleName("CS-401 syllabus.pdf");
    await userEvent.upload(screen.getByLabelText("Upload documents"), new File(["x"], "image.png", { type: "image/png" }), { applyAccept: false });
    expect(await screen.findByText("Upload a PDF, DOCX, TXT or EML file.")).toBeInTheDocument();
    expect(sent).toHaveLength(1);
  });

  it("uploads several files as a batch and shows a status for each file", async () => {
    mockApi({ "GET /api/v1/documents": { status: 200, body: [doc()] }, "GET /api/v1/deletions": { status: 200, body: [] } });
    const item = (index: number, name: string, status: string, extra: object = {}) => ({
      index, filename: name, status, document: status === "rejected" ? null : { ...UPLOADED, item_id: `n${index}` }, error: null, ...extra,
    });
    const names = Array.from({ length: 11 }, (_, i) => `week-${i + 1}.txt`);
    const sent = stubUpload([
      {
        status: 200,
        body: {
          items: names.slice(0, 10).map((n, i) => (i === 3 ? item(i, n, "duplicate", { document: { ...UPLOADED, duplicate_of: ID } }) : item(i, n, "created"))),
          created: 9, duplicates: 1, rejected: 0,
        },
      },
      {
        status: 200,
        body: {
          items: [item(0, names[10]!, "rejected", { error: { status: 409, code: "previously_deleted", detail: "You deleted this file before." } })],
          created: 0, duplicates: 0, rejected: 1,
        },
      },
      { status: 201, body: { ...UPLOADED, reupload_after_delete: true } },
    ]);
    renderWithQuery(<DocumentsView />);
    await screen.findByText("CS-401 syllabus.pdf");
    const files = [...names.map((n) => new File([n], n, { type: "text/plain" })), new File(["x"], "image.png", { type: "image/png" })];
    await userEvent.upload(screen.getByLabelText("Upload documents"), files, { applyAccept: false });

    expect(await screen.findByText("Uploaded 9 of 12 files. 1 already uploaded. 2 refused.")).toBeInTheDocument();
    // sent in requests of 10; the unsupported file never left the browser
    expect(sent.map((s) => s.url)).toEqual(["/api/v1/documents/batch", "/api/v1/documents/batch"]);
    expect(sent.map((s) => s.form.getAll("files").length)).toEqual([10, 1]);
    expect(sent[0]?.key).toBeTruthy();
    const list = screen.getByRole("list", { name: "Files in this upload" });
    const row = (name: string) => within(list).getByText(name).closest("li") as HTMLElement;
    expect(within(row("week-1.txt")).getByText("Uploaded")).toBeInTheDocument();
    expect(within(row("week-4.txt")).getByText("Already uploaded")).toBeInTheDocument();
    expect(within(row("week-4.txt")).getByRole("link", { name: "Go to “CS-401 syllabus.pdf”" })).toHaveAttribute("href", `#document-${ID}`);
    expect(within(row("image.png")).getByText("Upload a PDF, DOCX, TXT or EML file.")).toBeInTheDocument();
    expect(within(row("week-11.txt")).getByText("You deleted this file before.")).toBeInTheDocument();

    await userEvent.click(within(row("week-11.txt")).getByRole("button", { name: "Upload week-11.txt again" }));
    expect(await screen.findByText("Uploaded 10 of 12 files. 1 already uploaded. 1 refused.")).toBeInTheDocument();
    expect(sent[2]?.url).toBe("/api/v1/documents");
    expect(sent[2]?.form.get("confirm_reupload")).toBe("true");
  });

  it("refuses more than 100 files locally and marks the rest of a refused batch as not uploaded", async () => {
    mockApi({ "GET /api/v1/documents": { status: 200, body: [] }, "GET /api/v1/deletions": { status: 200, body: [] } });
    const sent = stubUpload([
      { status: 429, body: { status: 429, code: "rate_limited", detail: "Up to 100 files can be uploaded at a time." } },
    ]);
    renderWithQuery(<DocumentsView />);
    await screen.findByText(/No documents yet/);
    const many = (n: number) => Array.from({ length: n }, (_, i) => new File([`${i}`], `f${i}.txt`, { type: "text/plain" }));
    await userEvent.upload(screen.getByLabelText("Upload documents"), many(101));
    expect(await screen.findByText("Choose up to 100 files at a time. You chose 101.")).toBeInTheDocument();
    expect(sent).toHaveLength(0);

    await userEvent.upload(screen.getByLabelText("Upload documents"), many(12));
    expect(await screen.findByText("Uploaded 0 of 12 files. 12 not uploaded.")).toBeInTheDocument();
    expect(sent).toHaveLength(1);
    expect(screen.queryByText("Choose up to 100 files at a time. You chose 101.")).not.toBeInTheDocument();
  });

  it("shows a source's deletion as one row and retries a failed one", async () => {
    const failed: Deletion = {
      id: "src1",
      scope: "source",
      target: "s-upload",
      status: "partially_failed",
      requested_at: "2026-11-25T09:00:00Z",
      verified_at: null,
      residue: { chroma: 3, object: 0, postgres: 0, neo4j: 0 },
      tasks: [{ store: "chroma", status: "failed", removed: 0, attempts: 1, verified: false }],
      items: 2,
      items_completed: 1,
      retryable: true,
    };
    const child: Deletion = { ...failed, id: "i1", scope: "item", target: ID, items: null, items_completed: null, parent_id: "src1" };
    const calls = mockApi({
      "GET /api/v1/documents": { status: 200, body: [] },
      "GET /api/v1/deletions": { status: 200, body: [failed, child] },
      "POST /api/v1/deletions/src1/retry": { status: 202, body: { ...failed, status: "pending" } },
    });
    renderWithQuery(<DocumentsView />);
    expect(await screen.findByText(/all its data \(1 of 2 items deleted\)/)).toBeInTheDocument();
    // The item request shows in its source's row, not as a row of its own.
    expect(screen.getAllByText("Not finished yet; retrying")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/deletions/src1/retry"))).toBe(true));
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
