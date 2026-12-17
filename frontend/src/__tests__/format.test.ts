import { describe, expect, it } from "vitest";
import { humanize, pct, points } from "../lib/format";

describe("format helpers", () => {
  it("formats likelihood as a whole percentage", () => {
    expect(pct(0.1386)).toBe("14%");
  });

  it("formats effects as signed percentage points", () => {
    expect(points(-0.1466)).toBe("−15 pts");
    expect(points(0.01)).toBe("+1 pt");
    expect(points(-0.002)).toBe("−<1 pt");
  });

  it("turns upper-case EMR values into sentence case, keeping short codes", () => {
    expect(humanize("EMERGENCY ROOM - HOSPITAL")).toBe("Emergency room - hospital");
    expect(humanize("TX")).toBe("TX");
  });
});

describe("formatLikelihood", () => {
  it("never shows a likelihood as exactly 0% or 100%", async () => {
    const { formatLikelihood } = await import("../lib/format");
    expect(formatLikelihood(0.0049)).toBe("<1%");
    expect(formatLikelihood(0.0051)).toBe("1%");
    expect(formatLikelihood(0.137)).toBe("14%");
    expect(formatLikelihood(0.996)).toBe(">99%");
  });
});
