import { describe, expect, it } from "vitest";

import { describeSchedule, formToSchedule, scheduleToForm } from "@/lib/schedule";

describe("describeSchedule", () => {
  it("says manual, interval and cron in words", () => {
    expect(describeSchedule({ kind: "manual" } as never)).toBe("manual only");
    expect(describeSchedule({ kind: "interval", every_s: 86_400 } as never)).toBe("every day");
    expect(describeSchedule({ kind: "interval", every_s: 21_600 } as never)).toBe("every 6 hours");
    expect(describeSchedule({ kind: "cron", cron: "0 2 * * *" } as never)).toBe("cron 0 2 * * * (UTC)");
  });

  it("includes the backup window", () => {
    const s = { kind: "interval", every_s: 3600, window_start: "01:00", window_end: "05:00" } as never;
    expect(describeSchedule(s)).toBe("every hour, between 01:00 and 05:00 UTC");
  });
});

describe("the schedule form", () => {
  it("round-trips an interval", () => {
    const form = scheduleToForm({ kind: "interval", every_s: 7200 } as never);
    expect(form).toMatchObject({ kind: "interval", count: 2, unit: "hour" });
    expect(formToSchedule(form)).toMatchObject({ kind: "interval", every_s: 7200, cron: null, window_start: null });
  });

  it("only sends a window when it is switched on", () => {
    const base = scheduleToForm({ kind: "cron", cron: "0 3 * * *" } as never);
    expect(formToSchedule({ ...base, window: false }).window_start).toBeNull();
    expect(formToSchedule({ ...base, window: true })).toMatchObject({ window_start: "01:00", window_end: "05:00" });
  });
});
