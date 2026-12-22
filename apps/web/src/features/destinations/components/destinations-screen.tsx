"use client";

import { CloudUploadIcon, PlugZapIcon, PlusIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { CheckChip } from "@/components/status-chips";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { SimpleSelect } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { DestinationKind, DestinationOut } from "@/lib/api/types";
import { formatBytes, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";
import { KIND_LABEL } from "@/lib/status";

import { useDestinationActions, useDestinations } from "../api";

function where(d: DestinationOut): string {
  const c = d.config as Record<string, string | number | boolean | undefined>;
  if (d.kind === "local") return String(c.path ?? "");
  if (d.kind === "s3") return `${c.bucket ?? ""}${c.prefix ? `/${c.prefix}` : ""}${c.endpoint ? ` at ${c.endpoint}` : ""}`;
  return `${c.username ?? ""}@${c.host ?? ""}:${c.port ?? 22}${c.path ?? ""}`;
}

export function DestinationsScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  const q = useDestinations();
  const actions = useDestinationActions();
  const [adding, setAdding] = React.useState(false);
  const [removing, setRemoving] = React.useState<DestinationOut | null>(null);
  return (
    <>
      <PageHeader
        title="Destinations"
        description="Where encrypted copies are stored. Add more than one: if a destination is down, the backup still lands elsewhere and the missing copy is repaired when it returns."
        actions={admin && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-destination"><PlusIcon />Add a destination</Button>}
      />
      {!admin && <RoleNote className="mb-4">Admins manage destinations and their credentials.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={3} cols={5} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={CloudUploadIcon} title="No destinations yet" description="Add a local or mounted path, an S3-compatible bucket (AWS, Cloudflare R2, Backblaze B2, RustFS) or an SFTP server." action={admin ? <Button size="sm" onClick={() => setAdding(true)}>Add a destination</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow><TableHead>Destination <Hint term="destination" /></TableHead><TableHead>Kind</TableHead><TableHead>Status</TableHead><TableHead className="text-right">Stored</TableHead><TableHead className="text-right">Free</TableHead><TableHead className="w-24" /></TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((d) => (
                <TableRow key={d.id} data-qa="destination-row">
                  <TableCell><div className="font-medium">{d.name}</div><div className="max-w-[26rem] truncate text-[12px] text-muted-foreground" title={where(d)}>{where(d)}</div></TableCell>
                  <TableCell><Chip>{KIND_LABEL[d.kind]}</Chip></TableCell>
                  <TableCell><CheckChip status={d.status} /><div className="mt-1 text-[12px] text-muted-foreground" title={d.status_detail}>{d.status === "error" ? d.status_detail.slice(0, 70) : d.checked_at ? `${d.latency_ms ?? 0} ms, ${formatRelative(d.checked_at)}` : "not tested"}</div></TableCell>
                  <TableCell className="tabular text-right text-[12.5px]">{formatBytes(d.used_bytes)}<div className="text-muted-foreground">{d.artifacts} copies</div></TableCell>
                  <TableCell className="tabular text-right text-[12.5px]">{d.free_bytes != null ? formatBytes(d.free_bytes) : "n/a"}</TableCell>
                  <TableCell>{admin && <div className="flex justify-end gap-1">
                    <Button variant="subtle" size="icon-sm" aria-label={`Test ${d.name}`} disabled={actions.check.isPending} onClick={() => actions.check.mutate(d.id, { onSuccess: (r) => (r.status === "ok" ? toast.success(`${d.name} works`) : toast.error(r.status_detail)), onError: (e) => toast.error(errorMessage(e)) })}><PlugZapIcon /></Button>
                    <Button variant="subtle" size="icon-sm" aria-label={`Remove ${d.name}`} onClick={() => setRemoving(d)}><Trash2Icon /></Button>
                  </div>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <AddDestination open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Remove ${removing?.name ?? "this destination"}?`}
        description="Only a destination with no jobs and no stored copies can be removed."
        confirmLabel="Remove destination"
        pending={actions.remove.isPending}
        onConfirm={() => removing && actions.remove.mutate(removing.id, { onSuccess: () => { toast.success("Destination removed"); setRemoving(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
    </>
  );
}

function AddDestination({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const actions = useDestinationActions();
  const [name, setName] = React.useState("");
  const [kind, setKind] = React.useState<DestinationKind>("s3");
  const [v, setV] = React.useState<Record<string, string>>({});
  const [shared, setShared] = React.useState(false);
  const [create, setCreate] = React.useState(false);
  const [error, setError] = React.useState("");
  const set = (k: string, val: string) => setV((s) => ({ ...s, [k]: val }));
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    const body: { config: Record<string, unknown>; secrets: Record<string, string> } =
      kind === "local"
        ? { config: { path: v.path ?? "", shared }, secrets: {} }
        : kind === "s3"
          ? { config: { bucket: v.bucket, endpoint: v.endpoint, region: v.region || "us-east-1", prefix: v.prefix, create_bucket: create }, secrets: { access_key_id: v.access_key_id ?? "", secret_access_key: v.secret_access_key ?? "" } }
          : { config: { host: v.host, port: Number(v.port || 22), username: v.username, path: v.path || "/backups" }, secrets: { password: v.password ?? "", private_key: v.private_key ?? "" } };
    try {
      await actions.create.mutateAsync({ name, kind, ...body });
      onOpenChange(false);
      setName(""); setV({});
      toast.success("Destination added. Test it to confirm it works.");
    } catch (err) {
      setError(errorMessage(err));
    }
  }
  const text = (k: string, label: string, props: { placeholder?: string; type?: string; required?: boolean; hint?: string } = {}) => (
    <Field label={label} htmlFor={`d-${k}`} hint={props.hint}><Input id={`d-${k}`} type={props.type} placeholder={props.placeholder} required={props.required} autoComplete="off" value={v[k] ?? ""} onChange={(e) => set(k, e.target.value)} /></Field>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <form onSubmit={submit}>
          <DialogHeader><DialogTitle>Add a destination</DialogTitle><DialogDescription>Credentials are sealed and never shown again. Test the destination afterwards: it writes, reads back and deletes a probe file.</DialogDescription></DialogHeader>
          <DialogBody className="space-y-3">
            <Field label="Name" htmlFor="d-name"><Input id="d-name" value={name} onChange={(e) => setName(e.target.value)} required /></Field>
            <Field label="Kind" htmlFor="d-kind"><SimpleSelect id="d-kind" value={kind} onValueChange={(k) => setKind(k as DestinationKind)} options={[{ value: "s3", label: "S3-compatible bucket" }, { value: "sftp", label: "SFTP server" }, { value: "local", label: "Local or mounted path" }]} /></Field>
            {kind === "local" && (<>{text("path", "Absolute path", { placeholder: "/vault", required: true })}<div className="flex items-start gap-2 text-[13px]"><Switch checked={shared} onCheckedChange={setShared} aria-label="Shared with the control plane" /><span>The control plane mounts the same path<br /><span className="text-muted-foreground">Needed to download encrypted archives from the browser.</span></span></div></>)}
            {kind === "s3" && (<>{text("bucket", "Bucket", { required: true })}{text("endpoint", "Endpoint", { placeholder: "empty for AWS; https://<account>.r2.cloudflarestorage.com for R2", hint: "Cloudflare R2, Backblaze B2 and RustFS are the same adapter with an endpoint." })}{text("region", "Region", { placeholder: "us-east-1" })}{text("prefix", "Key prefix (optional)")}{text("access_key_id", "Access key id", { required: true })}{text("secret_access_key", "Secret access key", { type: "password", required: true })}<div className="flex items-center gap-2 text-[13px]"><Switch checked={create} onCheckedChange={setCreate} aria-label="Create the bucket if missing" />Create the bucket if it does not exist</div></>)}
            {kind === "sftp" && (<>{text("host", "Host", { required: true })}{text("port", "Port", { placeholder: "22" })}{text("username", "User", { required: true })}{text("path", "Directory", { placeholder: "/backups" })}{text("password", "Password", { type: "password" })}<Field label="Private key (alternative)" htmlFor="d-private_key"><Textarea id="d-private_key" rows={3} value={v.private_key ?? ""} onChange={(e) => set("private_key", e.target.value)} /></Field><p className="text-[12px] text-muted-foreground">The first successful test pins the server&apos;s host key; a changed key is refused afterwards.</p></>)}
            {error && <p role="alert" className="text-[12.5px] font-medium text-danger">{error}</p>}
          </DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={actions.create.isPending || !name}>Add destination</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
