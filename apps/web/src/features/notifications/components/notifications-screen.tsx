"use client";

import { BellIcon, PlusIcon, SendIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface, SurfaceHeader } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { SimpleSelect } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { ChannelOut } from "@/lib/api/types";
import { formatDateTime, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";

import { useChannelActions, useChannels, useNotificationEvents, useNotificationHistory } from "../api";

const KINDS = [
  { value: "email", label: "Email" },
  { value: "slack", label: "Slack webhook" },
  { value: "discord", label: "Discord webhook" },
  { value: "webhook", label: "Generic webhook (JSON)" },
];

const EVENT_LABEL: Record<string, string> = {
  "backup.failed": "A backup failed",
  "backup.partial": "A backup missed a destination",
  "integrity.failed": "A stored copy failed verification",
  "recovery.passed": "A recovery test passed",
  "recovery.failed": "A recovery test failed",
  "capacity.warning": "A destination is nearly full",
};

export function NotificationsScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  const q = useChannels();
  const history = useNotificationHistory();
  const actions = useChannelActions();
  const [adding, setAdding] = React.useState(false);
  const [removing, setRemoving] = React.useState<ChannelOut | null>(null);
  return (
    <>
      <PageHeader
        title="Notifications"
        description="Be told when a backup fails, a copy fails verification, a destination fills up, or a recovery test passes or fails."
        actions={admin && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-channel"><PlusIcon />Add a channel</Button>}
      />
      {!admin && <RoleNote className="mb-4">Admins manage notification channels.</RoleNote>}
      <div className="space-y-4">
        <Surface>
          {q.isError ? (
            <ErrorState error={q.error} onRetry={() => void q.refetch()} />
          ) : !q.data ? (
            <TableSkeleton rows={2} cols={4} />
          ) : q.data.length === 0 ? (
            <EmptyState icon={BellIcon} title="No channels yet" description="Add an email address, a Slack or Discord webhook, or any webhook that accepts JSON." action={admin ? <Button size="sm" onClick={() => setAdding(true)}>Add a channel</Button> : undefined} />
          ) : (
            <Table>
              <TableHeader><TableRow><TableHead>Channel</TableHead><TableHead>Sends</TableHead><TableHead>Last delivery</TableHead><TableHead className="w-28">Enabled</TableHead><TableHead className="w-20" /></TableRow></TableHeader>
              <TableBody>
                {q.data.map((c) => (
                  <TableRow key={c.id} data-qa="channel-row">
                    <TableCell><div className="font-medium">{c.name}</div><div className="text-[12px] text-muted-foreground">{KINDS.find((k) => k.value === c.kind)?.label} · {c.summary}</div></TableCell>
                    <TableCell className="text-[12.5px]">{c.events.length} event types</TableCell>
                    <TableCell className="text-[12.5px]">{c.last_status ? <><Chip tone={c.last_status === "sent" ? "success" : "danger"}>{c.last_status}</Chip><span className="ml-1.5 text-muted-foreground">{formatRelative(c.last_sent_at)}</span></> : "never"}{c.last_detail && <div className="text-[12px] text-danger">{c.last_detail}</div>}</TableCell>
                    <TableCell>{admin ? <Switch checked={c.enabled} aria-label={`Enable ${c.name}`} onCheckedChange={(v) => actions.toggle.mutate({ id: c.id, enabled: v })} /> : <Chip>{c.enabled ? "On" : "Off"}</Chip>}</TableCell>
                    <TableCell>{admin && <div className="flex justify-end gap-1"><Button variant="subtle" size="icon-sm" aria-label={`Send a test to ${c.name}`} onClick={() => actions.test.mutate(c.id, { onSuccess: (r) => (r.last_status === "sent" ? toast.success("Test sent") : toast.error(r.last_detail ?? "The test failed")), onError: (e) => toast.error(errorMessage(e)) })}><SendIcon /></Button><Button variant="subtle" size="icon-sm" aria-label={`Remove ${c.name}`} onClick={() => setRemoving(c)}><Trash2Icon /></Button></div>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Surface>
        <Surface>
          <SurfaceHeader title="Recent notifications" />
          <div className="divide-y divide-hairline px-5 pb-3" data-qa="notification-history">
            {!history.data || history.data.length === 0 ? <p className="py-3 text-[13px] text-muted-foreground">Nothing sent yet.</p> : history.data.slice(0, 12).map((e) => (
              <div key={e.id} className="flex items-center gap-3 py-2 text-[13px]"><span className="w-28 shrink-0 text-muted-foreground">{formatDateTime(e.created_at)}</span><span className="min-w-0 flex-1 truncate">{e.subject}</span><Chip tone={e.status === "sent" ? "success" : e.status === "pending" ? "neutral" : "danger"}>{e.status}</Chip></div>
            ))}
          </div>
        </Surface>
      </div>
      <AddChannel open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Remove ${removing?.name ?? "this channel"}?`}
        description="It stops receiving notifications."
        confirmLabel="Remove channel"
        pending={actions.remove.isPending}
        onConfirm={() => removing && actions.remove.mutate(removing.id, { onSuccess: () => { toast.success("Channel removed"); setRemoving(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
    </>
  );
}

function AddChannel({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const actions = useChannelActions();
  const events = useNotificationEvents();
  const [name, setName] = React.useState("");
  const [kind, setKind] = React.useState<ChannelOut["kind"]>("email");
  const [target, setTarget] = React.useState("");
  const [picked, setPicked] = React.useState<Set<string> | null>(null);
  const [error, setError] = React.useState("");
  const all = events.data ?? [];
  const chosen = picked ?? new Set(all);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <form onSubmit={async (e) => { e.preventDefault(); setError(""); try { await actions.create.mutateAsync({ name, kind, target, events: [...chosen] }); onOpenChange(false); setName(""); setTarget(""); toast.success("Channel added"); } catch (err) { setError(errorMessage(err)); } }}>
          <DialogHeader><DialogTitle>Add a notification channel</DialogTitle><DialogDescription>The address or URL is sealed at rest and never shown again.</DialogDescription></DialogHeader>
          <DialogBody className="space-y-3">
            <Field label="Name" htmlFor="n-name"><Input id="n-name" value={name} onChange={(e) => setName(e.target.value)} required /></Field>
            <Field label="Kind" htmlFor="n-kind"><SimpleSelect id="n-kind" value={kind} onValueChange={(v) => setKind(v as ChannelOut["kind"])} options={KINDS} /></Field>
            <Field label={kind === "email" ? "Addresses (comma separated)" : "Webhook URL"} htmlFor="n-target"><Input id="n-target" value={target} onChange={(e) => setTarget(e.target.value)} placeholder={kind === "email" ? "ops@example.com" : "https://hooks.slack.com/services/..."} required autoComplete="off" /></Field>
            <fieldset className="space-y-1.5"><legend className="mb-1 text-[13px] font-medium">Send me</legend>
              {all.map((ev) => (<label key={ev} className="flex items-center gap-2 text-[13px]"><Switch checked={chosen.has(ev)} aria-label={EVENT_LABEL[ev] ?? ev} onCheckedChange={(v) => { const next = new Set(chosen); if (v) next.add(ev); else next.delete(ev); setPicked(next); }} />{EVENT_LABEL[ev] ?? ev}</label>))}
            </fieldset>
            {error && <p role="alert" className="text-[12.5px] font-medium text-danger">{error}</p>}
          </DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={!name || !target || chosen.size === 0 || actions.create.isPending}>Add channel</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
