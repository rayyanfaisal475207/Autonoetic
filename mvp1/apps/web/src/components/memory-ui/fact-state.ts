import type { MemoryState } from "@/components/memory-ui/state-badge";
import type { Fact, FactVersion } from "@/lib/api";
import { currentVersion, isUncertain, versionStatus } from "@/lib/memory";

/** A fact's state in the one vocabulary (plan §4.1), for lists and cards. */
export function factState(fact: Fact): MemoryState {
  if (fact.group_status === "disputed") return "conflict";
  const version = currentVersion(fact);
  if (!version) return fact.versions.some((v) => v.claim_status === "pending_verification") ? "possible" : "earlier";
  return isUncertain(version) ? "possible" : "current";
}

/** One version's state, with the API's own words kept as the badge text ("Replaced",
 * "May be out of date"), so the meaning never changes, only the look. */
export function versionState(
  version: Pick<FactVersion, "claim_status" | "stale_after" | "valid_until">,
): { state: MemoryState; text: string } {
  const status = versionStatus(version);
  switch (version.claim_status) {
    case "superseded":
      return { state: "earlier", text: status.text };
    case "disputed":
      return { state: "conflict", text: status.text };
    case "pending_verification":
      return { state: "possible", text: status.text };
    case "current":
      if (status.text === "Past") return { state: "earlier", text: status.text };
      if (status.text === "May be out of date") return { state: "possible", text: status.text };
      return { state: "current", text: status.text };
    default:
      return { state: "earlier", text: status.text };
  }
}
