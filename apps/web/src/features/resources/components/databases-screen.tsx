"use client";

import { DatabaseIcon, PlugZapIcon, PlusIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { CheckChip } from "@/components/status-chips";
import { Surface } from "@/components/surface";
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
import { useServers } from "@/features/servers/api";
import { errorMessage } from "@/lib/api/errors";
import type { ConnectionOut } from "@/lib/api/types";
import { formatBytes, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";
import { KIND_LABEL } from "@/lib/status";

import { useConnectionActions, useConnections, type ConnectionInput } from "../api";

const ENGINES = [
  { value: "postgresql", label: "PostgreSQL" },
  { value: "mysql", label: "MySQL" },
  { value: "mariadb", label: "MariaDB" },
  { value: "sqlite", label: "SQLite" },
];
const PORTS: Record<string, number> = { postgresql: 5432, mysql: 3306, mariadb: 3306, sqlite: 0 };

export function DatabasesScreen() {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const q = useConnections();
  const actions = useConnectionActions();
  const [adding, setAdding] = React.useState(false);
  const [removing, setRemoving] = React.useState<ConnectionOut | null>(null);

  return (
    <>
      <PageHeader
        title="Databases"
        description="Connections the agent uses to take consistent dumps, and the targets you restore into. Passwords are sealed and never shown again."
        actions={operator && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-connection"><PlusIcon />Connect a database</Button>}
      />
      {!operator && <RoleNote className="mb-4">Operators and admins connect databases.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={4} cols={5} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={DatabaseIcon} title="No databases connected" description="Connect a PostgreSQL, MySQL, MariaDB or SQLite database. The agent on its server connects to it; nothing is opened to the internet." action={operator ? <Button size="sm" onClick={() => setAdding(true)}>Connect a database</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Connection</TableHead>
                <TableHead>Engine</TableHead>
                <TableHead>Server</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Size</TableHead>
                <TableHead className="w-24" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((c) => (
                <TableRow key={c.id} data-qa="connection-row">
                  <TableCell>
                    <div className="font-medium">{c.name}</div>
                    <div className="text-[12px] text-muted-foreground">{c.engine === "sqlite" ? c.path : `${c.username}@${c.host}:${c.port}/${c.database}`}</div>
                  </TableCell>
                  <TableCell><Chip>{KIND_LABEL[c.engine]}</Chip>{c.server_version && <span className="ml-1.5 text-[12px] text-muted-foreground">{c.server_version}</span>}</TableCell>
                  <TableCell className="text-[12.5px]">{c.server_name}</TableCell>
                  <TableCell>
                    <CheckChip status={c.status} />
                    <div className="mt-1 text-[12px] text-muted-foreground" title={c.status_detail}>{c.status === "error" ? c.status_detail.slice(0, 60) : c.checked_at ? `checked ${formatRelative(c.checked_at)}` : ""}</div>
                  </TableCell>
                  <TableCell className="tabular text-right text-[12.5px]">{c.size_bytes != null ? formatBytes(c.size_bytes) : "n/a"}{c.table_count != null && <div className="text-muted-foreground">{c.table_count} tables</div>}</TableCell>
                  <TableCell>
                    {operator && (
                      <div className="flex justify-end gap-1">
                        <Button variant="subtle" size="icon-sm" aria-label={`Test ${c.name}`} disabled={actions.check.isPending} onClick={() => actions.check.mutate(c.id, { onError: (e) => toast.error(errorMessage(e)) })}><PlugZapIcon /></Button>
                        <Button variant="subtle" size="icon-sm" aria-label={`Delete ${c.name}`} onClick={() => setRemoving(c)}><Trash2Icon /></Button>
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <ConnectDialog open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Delete ${removing?.name ?? "this connection"}?`}
        description="Backups already taken stay. A connection used by a backup job cannot be deleted."
        confirmLabel="Delete connection"
        pending={actions.remove.isPending}
        onConfirm={() => removing && actions.remove.mutate(removing.id, { onSuccess: () => { toast.success("Connection deleted"); setRemoving(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
    </>
  );
}

function ConnectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const servers = useServers();
  const actions = useConnectionActions();
  const empty: ConnectionInput = { server_id: "", name: "", engine: "postgresql", host: "", port: 5432, database: "", username: "", password: "", path: "", tls: false };
  const [f, setF] = React.useState<ConnectionInput>(empty);
  const [error, setError] = React.useState("");
  const set = <K extends keyof ConnectionInput>(k: K, v: ConnectionInput[K]) => setF((s) => ({ ...s, [k]: v }));
  const sqlite = f.engine === "sqlite";
  const options = (servers.data ?? []).map((s) => ({ value: s.id, label: `${s.name}${s.status === "ready" ? "" : " (offline)"}` }));
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const c = await actions.create.mutateAsync({ ...f, server_id: f.server_id || options[0]?.value || "" });
      onOpenChange(false);
      setF(empty);
      if (c.status === "ok") toast.success(`${c.name} connected`);
      else toast.warning(`${c.name} was saved but the check failed: ${c.status_detail}`);
    } catch (err) {
      setError(errorMessage(err));
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <form onSubmit={submit}>
          <DialogHeader>
            <DialogTitle>Connect a database</DialogTitle>
            <DialogDescription>The agent on the chosen server connects to it. A read-only user is enough for a backup; a restore target needs create rights.</DialogDescription>
          </DialogHeader>
          <DialogBody className="grid grid-cols-2 gap-3">
            <Field label="Name" className="col-span-2" htmlFor="c-name"><Input id="c-name" value={f.name} onChange={(e) => set("name", e.target.value)} required /></Field>
            <Field label="Engine" htmlFor="c-engine">
              <SimpleSelect id="c-engine" value={f.engine} onValueChange={(v) => { set("engine", v as ConnectionInput["engine"]); set("port", PORTS[v] ?? 0); }} options={ENGINES} />
            </Field>
            <Field label="Server" htmlFor="c-server">
              <SimpleSelect id="c-server" value={f.server_id || options[0]?.value || ""} onValueChange={(v) => set("server_id", v)} options={options} placeholder="Choose a server" />
            </Field>
            {sqlite ? (
              <Field label="Database file on the server" className="col-span-2" htmlFor="c-path"><Input id="c-path" value={f.path} onChange={(e) => set("path", e.target.value)} placeholder="/srv/data/app.db" required /></Field>
            ) : (
              <>
                <Field label="Host" htmlFor="c-host"><Input id="c-host" value={f.host} onChange={(e) => set("host", e.target.value)} placeholder="db.internal" required /></Field>
                <Field label="Port" htmlFor="c-port"><Input id="c-port" type="number" value={f.port} onChange={(e) => set("port", Number(e.target.value))} /></Field>
                <Field label="Database" htmlFor="c-db"><Input id="c-db" value={f.database} onChange={(e) => set("database", e.target.value)} required /></Field>
                <Field label="User" htmlFor="c-user"><Input id="c-user" value={f.username} onChange={(e) => set("username", e.target.value)} required /></Field>
                <Field label="Password" className="col-span-2" htmlFor="c-pass" hint="Sealed at rest. Never shown again."><Input id="c-pass" type="password" autoComplete="off" value={f.password} onChange={(e) => set("password", e.target.value)} /></Field>
                <div className="col-span-2 flex items-center gap-2 text-[13px]"><Switch checked={f.tls} onCheckedChange={(v) => set("tls", v)} aria-label="Require TLS" />Require TLS</div>
              </>
            )}
            {error && <p role="alert" className="col-span-2 text-[12.5px] font-medium text-danger">{error}</p>}
          </DialogBody>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={actions.create.isPending || !f.name || options.length === 0}>{actions.create.isPending ? "Connecting..." : "Connect"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
