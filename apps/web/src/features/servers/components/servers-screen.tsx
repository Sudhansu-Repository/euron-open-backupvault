"use client";

import { PlusIcon, RefreshCwIcon, ServerIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { CodeBlock } from "@/components/code-block";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { ServerStatusChip } from "@/components/status-chips";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { InstallCommand, ServerOut } from "@/lib/api/types";
import { formatBytes, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";

import { useServerActions, useServers } from "../api";

export function ServersScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  const q = useServers();
  const actions = useServerActions();
  const [adding, setAdding] = React.useState(false);
  const [command, setCommand] = React.useState<{ name: string; install: InstallCommand } | null>(null);
  const [removing, setRemoving] = React.useState<ServerOut | null>(null);

  async function reenroll(s: ServerOut) {
    try {
      setCommand({ name: s.name, install: await actions.reenroll.mutateAsync(s.id) });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Servers"
        description="The machines whose data is protected. Each runs a small agent that connects out to BackupVault, encrypts on the server, and never accepts a connection."
        actions={
          admin && (
            <Button size="sm" onClick={() => setAdding(true)} data-qa="add-server">
              <PlusIcon />
              Add a server
            </Button>
          )
        }
      />
      {!admin && <RoleNote className="mb-4">Admins register and remove servers.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={3} cols={5} />
        ) : q.data.length === 0 ? (
          <EmptyState
            icon={ServerIcon}
            title="No servers yet"
            description="A server is where your databases and files live. Add one and BackupVault gives you a one-line command that installs the agent."
            action={admin ? <Button size="sm" onClick={() => setAdding(true)}>Add a server</Button> : undefined}
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Server</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Agent <Hint term="agent" /></TableHead>
                <TableHead>Tools</TableHead>
                <TableHead className="text-right">Jobs</TableHead>
                <TableHead className="w-24" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((s) => (
                <TableRow key={s.id} data-qa="server-row">
                  <TableCell>
                    <div className="font-medium">{s.name}</div>
                    <div className="text-[12px] text-muted-foreground">{s.hostname ?? "not enrolled"}{s.os_name ? ` · ${s.os_name}` : ""}{s.arch ? ` ${s.arch}` : ""}</div>
                  </TableCell>
                  <TableCell>
                    <ServerStatusChip status={s.status} />
                    <div className="mt-1 text-[12px] text-muted-foreground">{s.last_seen_at ? `seen ${formatRelative(s.last_seen_at)}` : s.enrollment_pending ? "install command issued" : "never seen"}</div>
                  </TableCell>
                  <TableCell className="text-[12.5px]">
                    {s.agent_version ? `v${s.agent_version}` : "n/a"}
                    {s.scratch_free_bytes != null && <div className="text-muted-foreground">{formatBytes(s.scratch_free_bytes)} scratch free</div>}
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {Object.entries(s.tools ?? {}).filter(([, ok]) => ok).map(([t]) => (
                        <Chip key={t}>{t}</Chip>
                      ))}
                      {Object.keys(s.tools ?? {}).length === 0 && <span className="text-[12px] text-muted-foreground">unknown</span>}
                    </div>
                  </TableCell>
                  <TableCell className="tabular text-right">{s.jobs}</TableCell>
                  <TableCell>
                    {admin && (
                      <div className="flex justify-end gap-1">
                        <Button variant="subtle" size="icon-sm" aria-label={`New install command for ${s.name}`} onClick={() => void reenroll(s)}>
                          <RefreshCwIcon />
                        </Button>
                        <Button variant="subtle" size="icon-sm" aria-label={`Remove ${s.name}`} onClick={() => setRemoving(s)}>
                          <Trash2Icon />
                        </Button>
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <AddServer open={adding} onOpenChange={setAdding} onCreated={(name, install) => setCommand({ name, install })} />
      <InstallDialog value={command} onClose={() => setCommand(null)} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Remove ${removing?.name ?? "this server"}?`}
        description="Its agent is revoked and stops working. Servers with backup jobs cannot be removed."
        confirmLabel="Remove server"
        pending={actions.remove.isPending}
        onConfirm={() =>
          removing &&
          actions.remove.mutate(removing.id, {
            onSuccess: () => {
              toast.success("Server removed");
              setRemoving(null);
            },
            onError: (e) => toast.error(errorMessage(e)),
          })
        }
      />
    </>
  );
}

function AddServer({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (name: string, i: InstallCommand) => void }) {
  const actions = useServerActions();
  const [name, setName] = React.useState("");
  const [error, setError] = React.useState("");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const s = await actions.create.mutateAsync({ name: name.trim(), labels: [] });
      onOpenChange(false);
      setName("");
      onCreated(s.name, s.install);
    } catch (err) {
      setError(errorMessage(err));
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <form onSubmit={submit}>
          <DialogHeader>
            <DialogTitle>Add a server</DialogTitle>
            <DialogDescription>Name it after the machine. You get a one-time command to run on it next.</DialogDescription>
          </DialogHeader>
          <DialogBody>
            <Field label="Name" htmlFor="server-name" error={error}>
              <Input id="server-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="app-1" autoFocus required />
            </Field>
          </DialogBody>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={!name.trim() || actions.create.isPending}>{actions.create.isPending ? "Creating..." : "Create server"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function InstallDialog({ value, onClose }: { value: { name: string; install: InstallCommand } | null; onClose: () => void }) {
  return (
    <Dialog open={!!value} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Install the agent on {value?.name}</DialogTitle>
          <DialogDescription>{value?.install.note}</DialogDescription>
        </DialogHeader>
        <DialogBody className="space-y-3">
          <div data-qa="install-command"><CodeBlock value={value?.install.command ?? ""} label="Run as root on the server" /></div>
          <p className="text-[12.5px] text-muted-foreground">
            The command downloads the agent from this BackupVault, writes its configuration and starts it. The agent only connects out. This page updates when it checks in.
          </p>
        </DialogBody>
        <DialogFooter>
          <Button onClick={onClose}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
