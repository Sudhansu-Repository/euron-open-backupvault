"use client";

import * as React from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { useMe, useMeta } from "@/features/auth/api";
import { useCurrentOrg } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import { roleLabel, can } from "@/lib/roles";

import { useRenameOrg } from "../api";

export function SettingsScreen() {
  const { org, role } = useCurrentOrg();
  const me = useMe();
  const meta = useMeta();
  const rename = useRenameOrg();
  const admin = can(role, "admin");
  const [name, setName] = React.useState("");
  React.useEffect(() => setName(org?.name ?? ""), [org?.name]);
  return (
    <>
      <PageHeader title="Settings" description="The organization and this installation." />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Surface>
          <SurfaceHeader title="Organization" description="Everything BackupVault protects belongs to one organization." />
          <form
            className="grid gap-3 px-5 pb-5"
            onSubmit={(e) => {
              e.preventDefault();
              rename.mutate(name.trim(), { onSuccess: () => toast.success("Organization renamed"), onError: (err) => toast.error(errorMessage(err)) });
            }}
          >
            <Field label="Name" htmlFor="org-name"><Input id="org-name" value={name} onChange={(e) => setName(e.target.value)} disabled={!admin} /></Field>
            <div className="flex items-center gap-2 text-[13px] text-muted-foreground">You are <Chip>{roleLabel(role)}</Chip> here{me.data ? `, signed in as ${me.data.email}` : ""}.</div>
            {admin ? <Button type="submit" size="sm" className="self-start" disabled={rename.isPending || !name.trim() || name === org?.name}>Save</Button> : <RoleNote>Admins rename the organization.</RoleNote>}
          </form>
        </Surface>
        <Surface>
          <SurfaceHeader title="This installation" description="What the control plane is running with." />
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 px-5 pb-5 text-[13px]" data-qa="instance-info">
            {[
              ["Version", meta.data?.version],
              ["Environment", meta.data?.environment],
              ["Key sealing", meta.data?.key_mode === "kms" ? "AWS KMS" : meta.data?.key_mode === "local" ? "Local master key" : undefined],
              ["Run log storage", meta.data?.storage === "s3" ? "S3" : meta.data?.storage === "local" ? "Local disk" : undefined],
              ["Agent gateway", meta.data?.gateway_url],
            ].map(([k, v]) => (
              <div key={String(k)} className="min-w-0"><dt className="text-[11.5px] font-medium text-muted-foreground">{k}</dt><dd className="mt-0.5 truncate font-medium">{v ?? "..."}</dd></div>
            ))}
          </dl>
        </Surface>
      </div>
    </>
  );
}
