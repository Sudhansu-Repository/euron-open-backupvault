"use client";

import { Field } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { SimpleSelect } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import type { ScheduleForm } from "@/lib/schedule";

/** The schedule inputs shared by "create a job" and "edit a schedule". */
export function ScheduleFields({ value, onChange }: { value: ScheduleForm; onChange: (v: ScheduleForm) => void }) {
  const set = <K extends keyof ScheduleForm>(k: K, v: ScheduleForm[K]) => onChange({ ...value, [k]: v });
  return (
    <div className="space-y-3">
      <Field label="Run" htmlFor="sch-kind">
        <SimpleSelect id="sch-kind" value={value.kind} onValueChange={(v) => set("kind", v as ScheduleForm["kind"])} options={[{ value: "manual", label: "Only when I start it" }, { value: "interval", label: "Every so often" }, { value: "cron", label: "On a cron schedule (UTC)" }]} />
      </Field>
      {value.kind === "interval" && (
        <div className="grid grid-cols-2 gap-3">
          <Field label="Every" htmlFor="sch-count"><Input id="sch-count" type="number" min={1} value={value.count} onChange={(e) => set("count", Math.max(1, Number(e.target.value)))} /></Field>
          <Field label="Unit" htmlFor="sch-unit"><SimpleSelect id="sch-unit" value={value.unit} onValueChange={(v) => set("unit", v as ScheduleForm["unit"])} options={[{ value: "minute", label: "minutes" }, { value: "hour", label: "hours" }, { value: "day", label: "days" }]} /></Field>
        </div>
      )}
      {value.kind === "cron" && <Field label="Cron expression" htmlFor="sch-cron" hint="Five fields, UTC. 0 2 * * * is every day at 02:00."><Input id="sch-cron" className="font-mono" value={value.cron} onChange={(e) => set("cron", e.target.value)} /></Field>}
      {value.kind !== "manual" && (
        <>
          <div className="flex items-center gap-2 text-[13px]"><Switch checked={value.window} onCheckedChange={(v) => set("window", v)} aria-label="Only run inside a backup window" />Only start inside a backup window (UTC)</div>
          {value.window && (
            <div className="grid grid-cols-2 gap-3">
              <Field label="From" htmlFor="sch-start"><Input id="sch-start" type="time" value={value.start} onChange={(e) => set("start", e.target.value)} /></Field>
              <Field label="Until" htmlFor="sch-end"><Input id="sch-end" type="time" value={value.end} onChange={(e) => set("end", e.target.value)} /></Field>
            </div>
          )}
        </>
      )}
    </div>
  );
}
