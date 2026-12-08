import { NetworkError, csrfHeaders, toApiError, type BatchUpload, type Upload } from "@/lib/api";

/**
 * Multipart upload. The API reads the form itself (so its OpenAPI has no request body), hence
 * plain fetch here, with the same rules as the typed client: same-origin cookies, an
 * Idempotency-Key, and problem responses turned into ApiError.
 */
/** PDF, DOCX and TXT documents, and `.eml` emails as the fallback when Gmail is not connected (REQ-4.5-12). */
export const ACCEPTED = ".pdf,.docx,.txt,.eml,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,message/rfc822";
export const MAX_BYTES = 50 * 1024 * 1024;
/** The API takes at most 100 files per batch and per upload window (REQ-4.3-01). */
export const MAX_BATCH_FILES = 100;
/** Files per request, so each file's status arrives as its part of the batch finishes. */
export const BATCH_CHUNK = 10;

export async function uploadDocument(
  file: File,
  options: { itemId?: string; confirmReupload?: boolean; idempotencyKey?: string } = {},
): Promise<Upload> {
  const form = new FormData();
  form.append("file", file, file.name);
  if (options.confirmReupload) form.append("confirm_reupload", "true");
  const path = options.itemId
    ? `/api/v1/documents/${encodeURIComponent(options.itemId)}/versions`
    : "/api/v1/documents";
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      body: form,
      credentials: "same-origin",
      headers: {
        "Idempotency-Key": options.idempotencyKey ?? crypto.randomUUID(),
        ...csrfHeaders(),
      },
    });
  } catch (cause) {
    throw new NetworkError(cause);
  }
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw toApiError(response.status, body);
  return body as Upload;
}

/** Pre-checks that only save a round trip; the server validates every file regardless. */
export function precheck(file: File): string | null {
  if (file.size > MAX_BYTES) return "Files must be 50 MB or smaller.";
  if (!/\.(pdf|docx|txt|eml)$/i.test(file.name)) return "Upload a PDF, DOCX, TXT or EML file.";
  return null;
}

/** Several new documents in one request (`POST /documents/batch`): a status per file. */
export async function uploadBatch(files: File[], options: { idempotencyKey?: string } = {}): Promise<BatchUpload> {
  const form = new FormData();
  for (const file of files) form.append("files", file, file.name);
  let response: Response;
  try {
    response = await fetch("/api/v1/documents/batch", {
      method: "POST",
      body: form,
      credentials: "same-origin",
      headers: {
        "Idempotency-Key": options.idempotencyKey ?? crypto.randomUUID(),
        ...csrfHeaders(),
      },
    });
  } catch (cause) {
    throw new NetworkError(cause);
  }
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw toApiError(response.status, body);
  return body as BatchUpload;
}
