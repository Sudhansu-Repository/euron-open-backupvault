"use client";

import { Trash2Icon, UserPlusIcon } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { RoleNote } from "@/components/role-note";
import { Surface, SurfaceHeader } from "@/components/surface";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { SimpleSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useMe } from "@/features/auth/api";
import { useAddMember, useCurrentOrg, useMembers, useRemoveMember, useUpdateMember } from "@/features/orgs/api";
import { errorMessage } from "@/lib/api/errors";
import type { MemberRole } from "@/lib/api/types";
import { formatRelative, initials } from "@/lib/format";
import { can, MEMBER_ROLES, ROLE_DESCRIPTION, ROLE_LABEL } from "@/lib/roles";

export function TeamScreen() {
  const { org, role } = useCurrentOrg();
  const admin = can(role, "admin");
  return (
    <>
      <PageHeader title="Team" description={org ? `${org.name}: who can see, run and change what.` : undefined} />
      {!admin && <RoleNote className="mb-4">Admins add people and change roles.</RoleNote>}
      <TeamPanel admin={admin} />
    </>
  );
}

function TeamPanel({ admin }: { admin: boolean }) {
  const { orgId } = useCurrentOrg();
  const me = useMe();
  const q = useMembers(orgId);
  const add = useAddMember(orgId);
  const update = useUpdateMember(orgId);
  const remove = useRemoveMember(orgId);
  const [email, setEmail] = React.useState("");
  const [name, setName] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [newRole, setNewRole] = React.useState<MemberRole>("operator");
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.4fr_1fr]">
      <Surface>
        <SurfaceHeader title="People" description="Roles apply to the whole organization." />
        <div className="divide-y divide-hairline px-5 pb-3">
          {!q.data ? (
            <Skeleton className="mb-3 h-20" />
          ) : (
            q.data.map((m) => (
              <div key={m.user_id} className="flex flex-wrap items-center gap-3 py-3 text-[13px]" data-qa="member-row">
                <span className="flex size-8 items-center justify-center rounded-full bg-primary-soft text-[12px] font-semibold text-primary">{initials(m.name)}</span>
                <div className="min-w-0 flex-1">
                  <div className="font-medium">
                    {m.name} {m.user_id === me.data?.id && <span className="text-muted-foreground">(you)</span>}
                  </div>
                  <div className="text-[12px] text-muted-foreground">
                    {m.email}, {m.last_login_at ? `signed in ${formatRelative(m.last_login_at)}` : "never signed in"}
                  </div>
                </div>
                {admin ? (
                  <SimpleSelect
                    value={m.role}
                    size="sm"
                    className="w-32"
                    aria-label={`Role of ${m.name}`}
                    onValueChange={(v) => update.mutate({ userId: m.user_id, role: v as MemberRole }, { onError: (e) => toast.error(errorMessage(e)) })}
                    options={MEMBER_ROLES.map((r) => ({ value: r, label: ROLE_LABEL[r] }))}
                  />
                ) : (
                  <Chip>{ROLE_LABEL[m.role]}</Chip>
                )}
                {admin && m.user_id !== me.data?.id && (
                  <Button size="icon-xs" variant="ghost" aria-label={`Remove ${m.name}`} onClick={() => remove.mutate(m.user_id, { onError: (e) => toast.error(errorMessage(e)) })}>
                    <Trash2Icon />
                  </Button>
                )}
              </div>
            ))
          )}
        </div>
      </Surface>
      <div className="flex flex-col gap-4">
        <Surface>
          <SurfaceHeader title="Roles" />
          <dl className="grid gap-3 px-5 pb-5 text-[13px]">
            {MEMBER_ROLES.map((r) => (
              <div key={r}>
                <dt className="font-medium">{ROLE_LABEL[r]}</dt>
                <dd className="text-muted-foreground">{ROLE_DESCRIPTION[r]}</dd>
              </div>
            ))}
          </dl>
        </Surface>
        {admin && (
          <Surface>
            <SurfaceHeader title="Add a person" description="A new account needs a name and a temporary password." />
            <form
              className="grid gap-3 px-5 pb-5"
              onSubmit={(e) => {
                e.preventDefault();
                add.mutate(
                  { email, role: newRole, name: name || null, password: password || null },
                  { onSuccess: () => { toast.success(`${email} added`); setEmail(""); setName(""); setPassword(""); }, onError: (err) => toast.error(errorMessage(err)) },
                );
              }}
            >
              <Field label="Email" htmlFor="m-email">
                <Input id="m-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </Field>
              <Field label="Name" htmlFor="m-name" hint="Only for a new account">
                <Input id="m-name" value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label="Temporary password" htmlFor="m-pass" hint="10+ characters, upper and lower case, a digit">
                <Input id="m-pass" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
              <Field label="Role">
                <SimpleSelect value={newRole} onValueChange={(v) => setNewRole(v as MemberRole)} aria-label="Role" options={MEMBER_ROLES.map((r) => ({ value: r, label: ROLE_LABEL[r] }))} />
              </Field>
              <Button type="submit" size="sm" disabled={add.isPending}>
                <UserPlusIcon />
                Add person
              </Button>
            </form>
          </Surface>
        )}
      </div>
    </div>
  );
}

