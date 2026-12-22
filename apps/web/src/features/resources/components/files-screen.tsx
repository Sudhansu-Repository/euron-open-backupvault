"use client";

import { FolderTreeIcon, PlusIcon, Trash2Icon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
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
import { useServers } from "@/features/servers/api";
import { errorMessage } from "@/lib/api/errors";
import type { SourceOut } from "@/lib/api/types";
import { can } from "@/lib/roles";

import { useSourceActions, useSources } from "../api";

const lines = (s: string) => s.split("\n").map((l) => l.trim()).filter(Boolean);

export function FilesScreen() {
  const { role } = useCurrentOrg();
  const operator = can(role, "operator");
  const q = useSources();
  const actions = useSourceActions();
  const [adding, setAdding] = React.useState(false);
  const [removing, setRemoving] = React.useState<SourceOut | null>(null);
  return (
    <>
      <PageHeader
        title="File sources"
        description="Directories and application data, backed up as an archive with permissions, symlinks and timestamps preserved. Include and exclude patterns keep caches and logs out."
        actions={operator && <Button size="sm" onClick={() => setAdding(true)} data-qa="add-source"><PlusIcon />Add a file source</Button>}
      />
      {!operator && <RoleNote className="mb-4">Operators and admins add file sources.</RoleNote>}
      <Surface>
        {q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : !q.data ? (
          <TableSkeleton rows={3} cols={4} />
        ) : q.data.length === 0 ? (
          <EmptyState icon={FolderTreeIcon} title="No file sources yet" description="Pick the directories to protect, for example /var/www or /etc/nginx." action={operator ? <Button size="sm" onClick={() => setAdding(true)}>Add a file source</Button> : undefined} />
        ) : (
          <Table>
            <TableHeader>
              <TableRow><TableHead>Source</TableHead><TableHead>Server</TableHead><TableHead>Patterns</TableHead><TableHead className="text-right">Jobs</TableHead><TableHead className="w-12" /></TableRow>
            </TableHeader>
            <TableBody>
              {q.data.map((s) => (
                <TableRow key={s.id} data-qa="source-row">
                  <TableCell><div className="font-medium">{s.name}</div><div className="text-[12px] text-muted-foreground">{s.paths.join(", ")}</div></TableCell>
                  <TableCell className="text-[12.5px]">{s.server_name}</TableCell>
                  <TableCell><div className="flex flex-wrap gap-1">{s.exclude.map((p) => <Chip key={p} tone="warning">not {p}</Chip>)}{s.include.map((p) => <Chip key={p} tone="info">only {p}</Chip>)}{s.follow_symlinks && <Chip>follows symlinks</Chip>}</div></TableCell>
                  <TableCell className="tabular text-right">{s.jobs}</TableCell>
                  <TableCell>{operator && <Button variant="subtle" size="icon-sm" aria-label={`Delete ${s.name}`} onClick={() => setRemoving(s)}><Trash2Icon /></Button>}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Surface>
      <AddSource open={adding} onOpenChange={setAdding} />
      <ConfirmDialog
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={`Delete ${removing?.name ?? "this source"}?`}
        description="Backups already taken stay. A source used by a backup job cannot be deleted."
        confirmLabel="Delete source"
        pending={actions.remove.isPending}
        onConfirm={() => removing && actions.remove.mutate(removing.id, { onSuccess: () => { toast.success("Source deleted"); setRemoving(null); }, onError: (e) => toast.error(errorMessage(e)) })}
      />
    </>
  );
}

function AddSource({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const servers = useServers();
  const actions = useSourceActions();
  const [name, setName] = React.useState("");
  const [server, setServer] = React.useState("");
  const [paths, setPaths] = React.useState("");
  const [exclude, setExclude] = React.useState("");
  const [include, setInclude] = React.useState("");
  const [symlinks, setSymlinks] = React.useState(false);
  const [error, setError] = React.useState("");
  const options = (servers.data ?? []).map((s) => ({ value: s.id, label: s.name }));
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await actions.create.mutateAsync({ name, server_id: server || options[0]?.value || "", paths: lines(paths), include: lines(include), exclude: lines(exclude), follow_symlinks: symlinks });
      onOpenChange(false);
      setName(""); setPaths(""); setExclude(""); setInclude("");
      toast.success("File source added");
    } catch (err) {
      setError(errorMessage(err));
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <form onSubmit={submit}>
          <DialogHeader><DialogTitle>Add a file source</DialogTitle><DialogDescription>One absolute path per line. Patterns use * (not across directories) and ** (across them).</DialogDescription></DialogHeader>
          <DialogBody className="space-y-3">
            <Field label="Name" htmlFor="s-name"><Input id="s-name" value={name} onChange={(e) => setName(e.target.value)} required /></Field>
            <Field label="Server" htmlFor="s-server"><SimpleSelect id="s-server" value={server || options[0]?.value || ""} onValueChange={setServer} options={options} placeholder="Choose a server" /></Field>
            <Field label="Paths" htmlFor="s-paths"><Textarea id="s-paths" rows={3} value={paths} onChange={(e) => setPaths(e.target.value)} placeholder={"/srv/app\n/etc/nginx"} required /></Field>
            <Field label="Exclude" htmlFor="s-exclude" hint="For example *.log or cache/**"><Textarea id="s-exclude" rows={2} value={exclude} onChange={(e) => setExclude(e.target.value)} /></Field>
            <Field label="Only include (optional)" htmlFor="s-include"><Textarea id="s-include" rows={2} value={include} onChange={(e) => setInclude(e.target.value)} /></Field>
            <div className="flex items-center gap-2 text-[13px]"><Switch checked={symlinks} onCheckedChange={setSymlinks} aria-label="Follow symlinks" />Follow symbolic links to files</div>
            {error && <p role="alert" className="text-[12.5px] font-medium text-danger">{error}</p>}
          </DialogBody>
          <DialogFooter><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={actions.create.isPending || !name || !paths.trim()}>Add source</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
