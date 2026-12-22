import { describe, expect, it } from "vitest";

import { activeHref, NAV } from "@/lib/nav";

describe("nav", () => {
  it("marks the section a path belongs to", () => {
    expect(activeHref("/jobs")).toBe("/jobs");
    expect(activeHref("/jobs/abc")).toBe("/jobs");
    expect(activeHref("/history/1/")).toBe("/history");
    expect(activeHref("/admin/system")).toBe("/admin/system");
    expect(activeHref("/elsewhere")).toBeNull();
  });

  it("has the sixteen screens of the blueprint", () => {
    const hrefs = NAV.flatMap((g) => g.items).map((i) => i.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
    for (const h of ["/overview", "/servers", "/databases", "/files", "/jobs", "/schedules", "/destinations", "/history", "/restore", "/retention", "/security", "/notifications", "/team", "/audit", "/settings"]) {
      expect(hrefs).toContain(h);
    }
  });
});
