import type { Schedule } from "./api/types";

const UNITS: [number, string][] = [
  [86_400, "day"],
  [3600, "hour"],
  [60, "minute"],
];

/** "every 6 hours", "cron 0 2 * * * (UTC)", "manual only". */
export function describeSchedule(s: Schedule): string {
  let base = "manual only";
  if (s.kind === "interval" && s.every_s) {
    const unit = UNITS.find(([n]) => s.every_s! % n === 0) ?? [60, "minute"];
    const count = s.every_s / unit[0];
    base = `every ${count === 1 ? "" : `${count} `}${unit[1]}${count === 1 ? "" : "s"}`;
  } else if (s.kind === "cron" && s.cron) {
    base = `cron ${s.cron} (UTC)`;
  }
  return s.window_start && s.window_end ? `${base}, between ${s.window_start} and ${s.window_end} UTC` : base;
}

export type ScheduleForm = { kind: "manual" | "interval" | "cron"; count: number; unit: "minute" | "hour" | "day"; cron: string; window: boolean; start: string; end: string };

export const UNIT_SECONDS = { minute: 60, hour: 3600, day: 86_400 } as const;

export function formToSchedule(f: ScheduleForm): Schedule {
  return {
    kind: f.kind,
    every_s: f.kind === "interval" ? f.count * UNIT_SECONDS[f.unit] : null,
    cron: f.kind === "cron" ? f.cron.trim() : null,
    window_start: f.window ? f.start : null,
    window_end: f.window ? f.end : null,
  };
}

export function scheduleToForm(s: Schedule): ScheduleForm {
  const every = s.every_s ?? 86_400;
  const unit = every % 86_400 === 0 ? "day" : every % 3600 === 0 ? "hour" : "minute";
  return {
    kind: s.kind ?? "manual",
    count: Math.max(1, Math.round(every / UNIT_SECONDS[unit])),
    unit,
    cron: s.cron ?? "0 2 * * *",
    window: !!(s.window_start && s.window_end),
    start: s.window_start ?? "01:00",
    end: s.window_end ?? "05:00",
  };
}
