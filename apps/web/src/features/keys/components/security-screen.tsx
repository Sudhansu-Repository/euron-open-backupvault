"use client";

import { DownloadIcon, KeyRoundIcon, PlusIcon, RotateCwIcon, ShieldCheckIcon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { CodeBlock } from "@/components/code-block";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Hint } from "@/components/hint";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface } from "@/components/surface";
import { TableSkeleton } from "@/components/table-skeleton";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { KeyOut, RecoveryKeyOut } from "@/lib/api/types";
import { formatDate, formatRelative } from "@/lib/format";
import { can } from "@/lib/roles";

import { useKeyActions, useKeys } from "../api";

function Custody({ k }: { k: KeyOut }) {
  if (k.recovery_verified_at) return <Chip tone="success"><ShieldCheckIcon aria-hidden />Custody proven {formatRelative(k.recovery_verified_at)}</Chip>;
  if (k.recovery_exported_at) return <Chip tone="warning">Exported, not yet proven</Chip>;
  return <Chip tone="danger">Never exported</Chip>;
}

export function SecurityScreen() {
  const { role } = useCurrentOrg();
  const admin = can(role, "admin");
  const q = useKeys();
  const actions = useKeyActions();
  const [creating, setCreating] = React.useState(false);
  const [rotating, setRotating] = React.useState<KeyOut | null>(null);
  const [shown, setShown] = React.useState<{ name: string; out: RecoveryKeyOut } | null>(null);
  const [proving, setProving] = React.useState<KeyOut | null>(null);

  async function exportKey(k: KeyOut) {
    try {
      setShown({ name: `${k.name} v${k.version}`, out: await actions.exportKey.mutateAsync(k.id) });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <>
      <PageHeader
        title="Encryption"
        description="Every backup is encrypted on the server with its own data key, wrapped by the key below. BackupVault never stores the recovery key next to your data: you hold it, and you prove you do."
        actions={admin && <Button size="sm" onClick={() => setCreating(true)} data-qa="add-key"><PlusIcon />Create a key</Button>}
      />
      {!admin && <RoleNote className="mb-4">Admins create keys, export recovery keys and rotate them.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={2} cols={5} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={KeyRoundIcon} title="No encryption keys yet" description="Create a key before you create a backup job. Then export its recovery key and keep it somewhere that survives the loss of this server." action={admin ? <Button size="sm" onClick={() => setCreating(true)}>Create a key</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow><TableHead>Key</TableHead><TableHead>Status</TableHead><TableHead>Recovery key <Hint term="recoveryKey" /></TableHead><TableHead className="text-right">Jobs</TableHead><TableHead className="text-right">Backups</TableHead><TableHead className="w-44" /></TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((k) => (
                <TableRow key={k.id} data-qa="key-row">
                  <TableCell><div className="font-medium">{k.name} <span className="text-muted-foreground">v{k.version}</span></div><div className="font-mono text-[11.5px] text-muted-foreground">fingerprint {k.fingerprint}</div></TableCell>
                  <TableCell>{k.status === "active" ? <Chip tone="success">Active</Chip> : <Chip>Retired {k.retired_at ? formatDate(k.retired_at) : ""}</Chip>}</TableCell>
                  <TableCell><Custody k={k} /><div className="mt-1 text-[12px] text-muted-foreground">{k.recovery_exports > 0 ? `exported ${k.recovery_exports}x, last ${formatRelative(k.recovery_exported_at)}` : "not exported"}</div></TableCell>
                  <TableCell className="tabular text-right">{k.jobs}</TableCell>
                  <TableCell className="tabular text-right">{k.runs}</TableCell>
                  <TableCell>
                    {admin && (
                      <div className="flex justify-end gap-1.5">
                        <Button variant="outline" size="xs" onClick={() => void exportKey(k)} data-qa="export-key">Export</Button>
                        <Button variant="outline" size="xs" onClick={() => setProving(k)} data-qa="verify-key">Prove</Button>
                        {k.status === "active" && <Button variant="subtle" size="icon-xs" aria-label={`Rotate ${k.name}`} onClick={() => setRotating(k)}><RotateCwIcon /></Button>}
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <p className="mt-4 max-w-3xl text-[12.5px] leading-relaxed text-muted-foreground">
        To restore without BackupVault at all, download an encrypted archive and run <code className="font-mono">backupvault-restore extract --out DIR artifact.bva</code> with the recovery key in <code className="font-mono">BACKUPVAULT_RECOVERY_KEY</code>. It needs nothing else.
      </p>
      <CreateKey open={creating} onOpenChange={setCreating} />
      <ConfirmDialog
        open={!!rotating}
        onOpenChange={(o) => !o && setRotating(null)}
        title={`Rotate ${rotating?.name ?? "this key"}?`}
        description="A new version takes over for every job that uses it. The old version is retired but kept: backups made under it still need it to be restored. Export and prove the new recovery key afterwards."
        confirmLabel="Rotate key"
        destructive={false}
        pending={actions.rotate.isPending}
        onConfirm={() => rotating && actions.rotate.mutate(rotating.id, { onSuccess: () => { toast.success("Key rotated"); setRotating(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
      <ShowKey value={shown} onClose={() => setShown(null)} />
      <Prove k={proving} onClose={() => setProving(null)} />
    </>
  );
}

function CreateKey({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const actions = useKeyActions();
  const [name, setName] = React.useState("");
  const [error, setError] = React.useState("");
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <form onSubmit={async (e) => { e.preventDefault(); setError(""); try { await actions.create.mutateAsync(name.trim()); onOpenChange(false); setName(""); toast.success("Key created. Export its recovery key next."); } catch (err) { setError(errorMessage(err)); } }}>
          <DialogHeader><DialogTitle>Create an encryption key</DialogTitle><DialogDescription>A random 256-bit key. You can export its recovery key right after.</DialogDescription></DialogHeader>
          <DialogBody><Field label="Name" htmlFor="k-name" error={error}><Input id="k-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Production" required autoFocus /></Field></DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={!name.trim() || actions.create.isPending}>Create key</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ShowKey({ value, onClose }: { value: { name: string; out: RecoveryKeyOut } | null; onClose: () => void }) {
  function download() {
    if (!value) return;
    const blob = new Blob([`BackupVault recovery key: ${value.name}\nfingerprint: ${value.out.fingerprint}\n\n${value.out.recovery_key}\n`], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `recovery-key-${value.out.fingerprint}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <Dialog open={!!value} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader><DialogTitle>Recovery key for {value?.name}</DialogTitle><DialogDescription>{value?.out.instructions}</DialogDescription></DialogHeader>
        <DialogBody className="space-y-3">
          <CodeBlock value={value?.out.recovery_key ?? ""} label="Recovery key" />
          <p className="text-[12.5px] font-medium text-warning">This is shown now. It is not stored anywhere readable. Closing this window is final.</p>
        </DialogBody>
        <DialogFooter><Button variant="outline" onClick={download}><DownloadIcon />Download as a text file</Button><Button onClick={onClose}>I have stored it</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Prove({ k, onClose }: { k: KeyOut | null; onClose: () => void }) {
  const actions = useKeyActions();
  const [text, setText] = React.useState("");
  const [error, setError] = React.useState("");
  return (
    <Dialog open={!!k} onOpenChange={(o) => { if (!o) { onClose(); setText(""); setError(""); } }}>
      <DialogContent className="max-w-lg">
        <form onSubmit={async (e) => { e.preventDefault(); if (!k) return; setError(""); try { const r = await actions.verify.mutateAsync({ id: k.id, key: text }); toast.success(r.detail); onClose(); setText(""); } catch (err) { setError(errorMessage(err)); } }}>
          <DialogHeader><DialogTitle>Prove you hold the recovery key</DialogTitle><DialogDescription>Paste the key you wrote down. BackupVault checks that it opens the data key of a real backup made under {k?.name} v{k?.version}.</DialogDescription></DialogHeader>
          <DialogBody><Field label="Recovery key" htmlFor="k-text" error={error}><Textarea id="k-text" rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder="BVRK1-..." className="font-mono text-[12px]" required /></Field></DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" disabled={!text.trim() || actions.verify.isPending}>{actions.verify.isPending ? "Checking..." : "Verify custody"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
