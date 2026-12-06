import { NetworkError, csrfHeaders, toApiError, type Upload } from "@/lib/api";

/**
 * Multipart upload. The API reads the form itself (so its OpenAPI has no request body), hence
 * plain fetch here, with the same rules as the typed client: same-origin cookies, an
 * Idempotency-Key, and problem responses turned into ApiError.
 */
export const ACCEPTED = ".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain";
export const MAX_BYTES = 50 * 1024 * 1024;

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
  if (!/\.(pdf|docx|txt)$/i.test(file.name)) return "Upload a PDF, DOCX or TXT file.";
  return null;
}
