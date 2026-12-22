import { describe, expect, it } from "vitest";

import { ARTIFACT, CHECK, inMotion, LEVEL, look, RESTORE, RUN, SERVER, TEST } from "@/lib/status";

describe("status looks", () => {
  it("gives every state a label and a tone", () => {
    for (const map of [RUN, ARTIFACT, SERVER, CHECK, RESTORE, TEST, LEVEL]) {
      for (const l of Object.values(map)) {
        expect(l.label.length).toBeGreaterThan(0);
        expect(["success", "warning", "danger", "info", "primary", "neutral"]).toContain(l.tone);
      }
    }
  });

  it("never shows a never-tested backup as recoverable", () => {
    expect(LEVEL.unproven.tone).not.toBe("success");
    expect(LEVEL.recoverable.tone).toBe("success");
    expect(LEVEL.at_risk.tone).toBe("danger");
  });

  it("falls back to the raw state for an unknown one", () => {
    expect(look(RUN, "mystery")).toEqual({ label: "mystery", tone: "neutral" });
  });

  it("knows which states change by themselves", () => {
    expect(inMotion("running")).toBe(true);
    expect(inMotion("queued")).toBe(true);
    expect(inMotion("succeeded")).toBe(false);
  });
});
