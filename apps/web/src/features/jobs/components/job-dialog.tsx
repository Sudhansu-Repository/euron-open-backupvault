"use client";

import * as React from "react";
import { toast } from "sonner";

import { Segmented } from "@/components/segmented";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { SimpleSelect } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useDestinations } from "@/features/destinations/api";
import { useKeys } from "@/features/keys/api";
import { usePolicies } from "@/features/policies/api";
import { useConnections, useSources } from "@/features/resources/api";
import { errorMessage } from "@/lib/api/errors";
import { formToSchedule, type ScheduleForm } from "@/lib/schedule";

import { useJobActions } from "../api";
import { ScheduleFields } from "./schedule-fields";

const DEFAULT_SCHEDULE: ScheduleForm = { kind: "interval", count: 1, unit: "day", cron: "0 2 * * *", window: false, start: "01:00", end: "05:00" };

export function JobDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated?: (id: string) => void }) {
  const actions = useJobActions();
  const conns = useConnections();
  const srcs = useSources();
  const dests = useDestinations();
  const keys = useKeys();
  const pols = usePolicies();
  const [name, setName] = React.useState("");
  const [kind, setKind] = React.useState<"database" | "files">("database");
  const [resource, setResource] = React.useState("");
  const [picked, setPicked] = React.useState<Set<string>>(new Set());
  const [keyId, setKeyId] = React.useState("");
  const [policyId, setPolicyId] = React.useState("");
  const [sched, setSched] = React.useState<ScheduleForm>(DEFAULT_SCHEDULE);
  const [mode, setMode] = React.useState<"full" | "incremental">("full");
  const [verify, setVerify] = React.useState(true);
  const [testDays, setTestDays] = React.useState("");
  const [error, setError] = React.useState("");

  const resources = (kind === "database" ? (conns.data ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.engine})` })) : (srcs.data ?? []).map((s) => ({ value: s.id, label: s.name })));
  const activeKeys = (keys.data ?? []).filter((k) => k.status === "active").map((k) => ({ value: k.id, label: `${k.name} v${k.version}` }));
  const chosenResource = resource || resources[0]?.value || "";
  const chosenKey = keyId || activeKeys[0]?.value || "";
  const chosenDests = picked.size ? [...picked] : dests.data?.[0] ? [dests.data[0].id] : [];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const job = await actions.create.mutateAsync({
        name: name.trim(),
        connection_id: kind === "database" ? chosenResource : null,
        source_id: kind === "files" ? chosenResource : null,
        destination_ids: chosenDests,
        key_id: chosenKey,
        policy_id: policyId || null,
        schedule: formToSchedule(sched),
        enabled: true,
        mode: kind === "files" ? mode : "full",
        full_every: 7,
        verify_after: verify,
        recovery_test_every_days: testDays ? Number(testDays) : null,
      });
      onOpenChange(false);
      setName("");
      toast.success(`${job.name} created`);
      onCreated?.(job.id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  const missing = resources.length === 0 ? (kind === "database" ? "Connect a database first." : "Add a file source first.") : (dests.data ?? []).length === 0 ? "Add a destination first." : activeKeys.length === 0 ? "Create an encryption key first." : "";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92dvh] max-w-xl overflow-y-auto">
        <form onSubmit={submit}>
          <DialogHeader><DialogTitle>Create a backup job</DialogTitle><DialogDescription>What to protect, where the encrypted copies go, when it runs, and how it is proven.</DialogDescription></DialogHeader>
          <DialogBody className="space-y-4">
            <Field label="Name" htmlFor="j-name"><Input id="j-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Orders database, nightly" required /></Field>
            <Field label="Protect"><Segmented ariaLabel="What to protect" value={kind} onChange={(v) => { setKind(v); setResource(""); }} options={[{ value: "database", label: "A database" }, { value: "files", label: "Files and folders" }]} /></Field>
            <Field label={kind === "database" ? "Database" : "File source"} htmlFor="j-res"><SimpleSelect id="j-res" value={chosenResource} onValueChange={setResource} options={resources} placeholder="Choose one" /></Field>
            <fieldset className="space-y-1.5"><legend className="mb-1 text-[13px] font-medium">Store copies at</legend>
              {(dests.data ?? []).map((d, i) => (<label key={d.id} className="flex items-center gap-2 text-[13px]"><Switch checked={picked.size ? picked.has(d.id) : i === 0} aria-label={`Store at ${d.name}`} onCheckedChange={(v) => { const next = new Set(picked.size ? picked : chosenDests); if (v) next.add(d.id); else next.delete(d.id); setPicked(next); }} />{d.name} <span className="text-muted-foreground">({d.kind})</span></label>))}
              <p className="text-[12px] text-muted-foreground">Two or more destinations means one outage cannot lose the backup.</p>
            </fieldset>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Encryption key" htmlFor="j-key"><SimpleSelect id="j-key" value={chosenKey} onValueChange={setKeyId} options={activeKeys} placeholder="Choose a key" /></Field>
              <Field label="Retention" htmlFor="j-pol"><SimpleSelect id="j-pol" value={policyId} onValueChange={setPolicyId} options={[{ value: "", label: "Keep everything" }, ...(pols.data ?? []).map((p) => ({ value: p.id, label: p.name }))]} /></Field>
            </div>
            <ScheduleFields value={sched} onChange={setSched} />
            {kind === "files" && <Field label="Backup mode" hint="Incremental stores only what changed since the last backup."><Segmented ariaLabel="Backup mode" value={mode} onChange={setMode} options={[{ value: "full", label: "Full each time" }, { value: "incremental", label: "Incremental" }]} /></Field>}
            <div className="flex items-center gap-2 text-[13px]"><Switch checked={verify} onCheckedChange={setVerify} aria-label="Verify every copy" />Verify every copy after it is written</div>
            <Field label="Test-restore every (days, optional)" htmlFor="j-test" hint="Restores the newest backup into a throwaway target and checks it. This is what makes the readiness score trustworthy."><Input id="j-test" type="number" min={1} value={testDays} onChange={(e) => setTestDays(e.target.value)} placeholder="7" /></Field>
            {(missing || error) && <p role="alert" className="text-[12.5px] font-medium text-danger">{error || missing}</p>}
          </DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={!!missing || !name.trim() || actions.create.isPending}>{actions.create.isPending ? "Creating..." : "Create job"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
