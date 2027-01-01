/** The product terms the API serves in component tests (GET /api/v1/terms/product). */
export const TERMS = {
  version: "1.0",
  text: "Autonoetic is a research prototype built as a final-year project.\n\nAutonoetic never changes your calendars or other accounts.",
};

export const TERMS_ROUTE = { "GET /api/v1/terms/product": { status: 200, body: TERMS } };
