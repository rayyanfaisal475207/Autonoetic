import { readFileSync } from "node:fs";
import { join } from "node:path";

/**
 * The product terms as the server serves them (GET /api/v1/terms/product, REQ-4.1-01): read
 * from the server's own config file, so the e2e tests show and check the real text in full.
 */
const config = JSON.parse(
  readFileSync(join(__dirname, "..", "..", "..", "config", "accounts", "product-terms.json"), "utf-8"),
) as { version: string; paragraphs: string[] };

export const TERMS = { version: config.version, text: config.paragraphs.join("\n\n") };
export const TERMS_PARAGRAPHS = config.paragraphs;
export const TERMS_PATH = "/api/v1/terms/product";
