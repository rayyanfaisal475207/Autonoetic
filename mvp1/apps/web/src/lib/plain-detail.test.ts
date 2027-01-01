import { describe, expect, it } from "vitest";

import { plainDetail } from "@/lib/api";

// M3-26 (QUAL-09): a server detail reads as a sentence, without the machine code clients match on.
describe("plainDetail", () => {
  it("drops a leading machine code", () => {
    expect(plainDetail("owner_required: Say who owns this commitment, then save again.")).toBe(
      "Say who owns this commitment, then save again.",
    );
    expect(plainDetail("OPTION_NOT_OFFERED: recommit is not offered for this goal")).toBe(
      "Recommit is not offered for this goal.",
    );
  });

  it("makes a fragment a sentence and leaves a sentence alone", () => {
    expect(plainDetail("the commitment changed; reload it")).toBe("The commitment changed; reload it.");
    expect(plainDetail("Choose a range of 1 to 92 days.")).toBe("Choose a range of 1 to 92 days.");
    expect(plainDetail("Google: not now")).toBe("Google: not now.");
  });
});
