import { describe, expect, it } from "vitest";

import { can, isMemberRole, roleLabel } from "@/lib/roles";

describe("roles", () => {
  it("ranks viewer below operator below admin", () => {
    expect(can("viewer", "viewer")).toBe(true);
    expect(can("viewer", "operator")).toBe(false);
    expect(can("operator", "operator")).toBe(true);
    expect(can("operator", "admin")).toBe(false);
    expect(can("admin", "operator")).toBe(true);
  });

  it("treats an unknown or missing role as having no access", () => {
    expect(can(undefined, "viewer")).toBe(false);
    expect(can("owner", "viewer")).toBe(false);
    expect(isMemberRole("operator")).toBe(true);
    expect(isMemberRole("owner")).toBe(false);
    expect(roleLabel(null)).toBe("Unknown");
  });
});
