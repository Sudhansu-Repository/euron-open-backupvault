import { describe, expect, it } from "vitest";

import { loginUrl, safeNext } from "@/lib/auth-redirect";

describe("loginUrl", () => {
  it("builds a next param for a protected page", () => {
    expect(loginUrl("/jobs/job-1/history", "?run=abc")).toBe("/login?next=%2Fjobs%2Fjob-1%2Fhistory%3Frun%3Dabc");
  });
  it("never loops back to /login itself", () => {
    expect(loginUrl("/login")).toBe("/login");
  });
  it("adds the expired reason when given", () => {
    expect(loginUrl("/overview", "", "expired")).toBe("/login?next=%2Foverview&reason=expired");
  });
});

describe("safeNext", () => {
  it("accepts a plain same-origin path", () => {
    expect(safeNext("/jobs/job-1/history")).toBe("/jobs/job-1/history");
  });
  it("falls back home for a missing or relative value", () => {
    expect(safeNext(null)).toBe("/overview");
    expect(safeNext(undefined)).toBe("/overview");
    expect(safeNext("not-a-path")).toBe("/overview");
  });
  it("rejects a protocol-relative or backslash trick that browsers resolve to another host", () => {
    expect(safeNext("//evil.com")).toBe("/overview");
    expect(safeNext("/\\evil.com")).toBe("/overview");
  });
  it("never sends someone back to /login", () => {
    expect(safeNext("/login")).toBe("/overview");
    expect(safeNext("/login?next=/projects")).toBe("/overview");
  });
  it("keeps the search and hash of an accepted path", () => {
    expect(safeNext("/jobs/job-1/history?run=abc#top")).toBe("/jobs/job-1/history?run=abc#top");
  });
});
