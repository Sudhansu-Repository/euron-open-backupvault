"use client";

import { PlusIcon, ShieldCheckIcon, TimerResetIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { PolicyOut } from "@/lib/api/types";
import { can } from "@/lib/roles";

import { usePolicies, usePolicyActions, type PolicyInput } from "../api";

export function RetentionScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  const q = usePolicies();
  const actions = usePolicyActions();
  const [adding, setAdding] = React.useState(false);
  const [removing, setRemoving] = React.useState<PolicyOut | null>(null);
  return (
    <>
      <PageHeader
        title="Retention"
        description="How many backups to keep. Whatever a policy says, BackupVault never deletes a protected backup, the newest verified one, or one a kept incremental backup builds on."
        actions={admin && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-policy"><PlusIcon />Create a policy</Button>}
      />
      {!admin && <RoleNote className="mb-4">Admins manage retention policies.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={3} cols={6} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={TimerResetIcon} title="No retention policies" description="Without a policy a job keeps every backup forever. Create one to keep, for example, the last 7 plus one a week for a month." action={admin ? <Button size="sm" onClick={() => setAdding(true)}>Create a policy</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow><TableHead>Policy <Hint term="retention" /></TableHead><TableHead className="text-right">Last</TableHead><TableHead className="text-right">Daily</TableHead><TableHead className="text-right">Weekly</TableHead><TableHead className="text-right">Monthly</TableHead><TableHead className="text-right">Max age</TableHead><TableHead className="text-right">Jobs</TableHead><TableHead className="w-12" /></TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((p) => (
                <TableRow key={p.id} data-qa="policy-row">
                  <TableCell className="font-medium">{p.name}</TableCell>
                  <TableCell className="tabular text-right">{p.keep_last}</TableCell>
                  <TableCell className="tabular text-right">{p.keep_daily}</TableCell>
                  <TableCell className="tabular text-right">{p.keep_weekly}</TableCell>
                  <TableCell className="tabular text-right">{p.keep_monthly}</TableCell>
                  <TableCell className="tabular text-right">{p.max_age_days ? `${p.max_age_days} d` : "none"}</TableCell>
                  <TableCell className="tabular text-right">{p.jobs}</TableCell>
                  <TableCell>{admin && <Button variant="subtle" size="icon-sm" aria-label={`Delete ${p.name}`} onClick={() => setRemoving(p)}><Trash2Icon /></Button>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <div className="mt-4 flex max-w-3xl items-start gap-2 text-[12.5px] leading-relaxed text-muted-foreground"><ShieldCheckIcon className="mt-0.5 size-4 shrink-0 text-savings" aria-hidden />Retention runs after every successful backup. Deletions are carried out through an agent and recorded in the audit log.</div>
      <AddPolicy open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Delete ${removing?.name ?? "this policy"}?`}
        description="A policy used by a job cannot be deleted."
        confirmLabel="Delete policy"
        pending={actions.remove.isPending}
        onConfirm={() => removing && actions.remove.mutate(removing.id, { onSuccess: () => { toast.success("Policy deleted"); setRemoving(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
    </>
  );
}

function AddPolicy({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const actions = usePolicyActions();
  const [f, setF] = React.useState<PolicyInput>({ name: "", keep_last: 7, keep_daily: 7, keep_weekly: 4, keep_monthly: 6, max_age_days: null });
  const [error, setError] = React.useState("");
  const num = (k: keyof PolicyInput, label: string) => (
    <Field label={label} htmlFor={`p-${k}`}><Input id={`p-${k}`} type="number" min={0} value={Number(f[k] ?? 0)} onChange={(e) => setF((s) => ({ ...s, [k]: Number(e.target.value) }))} /></Field>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <form onSubmit={async (e) => { e.preventDefault(); setError(""); try { await actions.create.mutateAsync(f); onOpenChange(false); toast.success("Policy created"); } catch (err) { setError(errorMessage(err)); } }}>
          <DialogHeader><DialogTitle>Create a retention policy</DialogTitle><DialogDescription>A backup is kept if any rule keeps it. Zero turns a rule off.</DialogDescription></DialogHeader>
          <DialogBody className="grid grid-cols-2 gap-3">
            <Field label="Name" className="col-span-2" htmlFor="p-name"><Input id="p-name" value={f.name} onChange={(e) => setF((s) => ({ ...s, name: e.target.value }))} required /></Field>
            {num("keep_last", "Keep the last")}{num("keep_daily", "Keep one a day for (days)")}{num("keep_weekly", "Keep one a week for (weeks)")}{num("keep_monthly", "Keep one a month for (months)")}
            <Field label="Delete anything older than (days, optional)" className="col-span-2" htmlFor="p-age"><Input id="p-age" type="number" min={1} value={f.max_age_days ?? ""} onChange={(e) => setF((s) => ({ ...s, max_age_days: e.target.value ? Number(e.target.value) : null }))} /></Field>
            {error && <p role="alert" className="col-span-2 text-[12.5px] font-medium text-danger">{error}</p>}
          </DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={!f.name || actions.create.isPending}>Create policy</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
