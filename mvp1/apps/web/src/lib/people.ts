import { api, type PersonDetail, type ReviewItem, unwrap } from "@/lib/api";

/** Where an alias was seen, in words. */
const SOURCE_TEXT: Record<string, string> = {
  calendar: "Calendar",
  gmail: "Gmail",
  eml: "Uploaded email",
  drive: "Google Drive",
  extraction: "A document",
  user: "You",
  contacts: "Contacts",
  browser: "Browser",
  github: "GitHub",
  jira: "Jira",
  backfill: "Earlier memory",
};

export function sourceText(sourceType: string): string {
  return SOURCE_TEXT[sourceType] ?? sourceType;
}

const RELATION_TEXT: Record<string, { outgoing: string; incoming: string }> = {
  supervised_by: { outgoing: "Supervised or led by", incoming: "Supervises or leads" },
  member_of: { outgoing: "Member of", incoming: "Has member" },
  works_on: { outgoing: "Works on", incoming: "Worked on by" },
};

/** "Supervises or leads FYP": a relationship as the person page reads it. */
export function relationText(relation: PersonDetail["relationships"][number]): string {
  const words = RELATION_TEXT[relation.predicate];
  const verb = words ? words[relation.direction] : relation.predicate.replace(/_/g, " ");
  return `${verb} ${relation.other_name}`;
}

export function attributeText(attribute: PersonDetail["attributes"][number]): string {
  const label = attribute.predicate.replace(/_/g, " ");
  return attribute.qualifier ? `${attribute.qualifier} ${label}` : label;
}

export function citedText(count: number): string {
  return count === 1 ? "1 source" : `${count} sources`;
}

const DECISION_TEXT: Record<string, string> = {
  USER_SAME: "you said they are the same person",
  USER_MERGE: "you merged them",
  USER_UNMERGE: "you separated them",
  EMAIL_EXACT: "the same email address",
  GITHUB_LOGIN_EXACT: "the same GitHub login",
};

export function historyText(entry: PersonDetail["history"][number]): string {
  const what = entry.decision === "merge" ? "Merged" : "Separated";
  const why = DECISION_TEXT[entry.reason_code] ?? entry.reason_code.toLowerCase().replace(/_/g, " ");
  return `${what}: ${why}`;
}

/** Why a pair was asked about, in words (never a bare score). */
export function reviewReasons(item: ReviewItem): string[] {
  const reasons = ["The names match"];
  if (item.context_overlap) reasons.push("they appear in the same thread, meeting or with the same people");
  if (item.email_domain_match) reasons.push("their email addresses share a domain");
  return reasons;
}

export async function fetchPeople(q?: string) {
  return unwrap(api().GET("/api/v1/entities", { params: { query: q ? { q } : {} } }));
}

export async function fetchPerson(id: string) {
  return unwrap(api().GET("/api/v1/entities/{entity_id}", { params: { path: { entity_id: id } } }));
}

export async function fetchReview() {
  return unwrap(api().GET("/api/v1/identity-review"));
}

/** One identity question (M3-22b): the open pairs that join the same people, directly or through
 * one another. The feed holds one item per question; a pair with no question is one on its own. */
export interface ReviewQuestion {
  id: string;
  pairs: ReviewItem[];
  /** Everyone the question is about, once each, in the order they first appear. */
  people: NonNullable<ReviewItem["first"]>[];
}

/** Groups review pairs by ``question_id``, keeping the API's order of first appearance. */
export function groupByQuestion(items: readonly ReviewItem[]): ReviewQuestion[] {
  const questions = new Map<string, ReviewQuestion>();
  for (const item of items) {
    const id = item.question_id ?? item.id;
    let question = questions.get(id);
    if (!question) {
      question = { id, pairs: [], people: [] };
      questions.set(id, question);
    }
    question.pairs.push(item);
    for (const person of [item.first, item.second]) {
      if (person && !question.people.some((p) => p.id === person.id)) question.people.push(person);
    }
  }
  return [...questions.values()];
}

/** "Ali Khan, A. Khan and Ali": the names a question is about. */
export function namesText(people: readonly { display_name: string }[]): string {
  const names = people.map((p) => p.display_name);
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}
