/**
 * The product terms shown at registration. The exact text is sent with the registration and
 * its hash is stored as the consent record, so change the version whenever the text changes.
 */
export const PRODUCT_TERMS = {
  version: "1.0",
  text: [
    "Autonoetic is a research prototype built as a final-year project.",
    "It keeps an evidence-backed memory from the documents you upload and the calendars you choose to connect, and uses it to answer your questions with citations.",
    "Only synthetic test data may be used on this environment. Do not upload real personal information.",
    "Your data is used only for the purposes you allow on each source. You can withdraw these terms, change source permissions, disconnect sources or delete documents at any time; deletions are verified across every store.",
    "Autonoetic never changes your calendars or other accounts.",
  ].join("\n\n"),
} as const;
