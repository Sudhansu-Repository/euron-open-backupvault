import type { MemberRole, Role } from "./api/types";

export function isInstanceAdmin(role: Role | string | null | undefined): boolean {
  return role === "admin";
}

export const MEMBER_ROLES: readonly MemberRole[] = ["viewer", "operator", "admin"] as const;
const RANK: Record<MemberRole, number> = { viewer: 0, operator: 1, admin: 2 };

export const ROLE_LABEL: Record<MemberRole, string> = { viewer: "Viewer", operator: "Operator", admin: "Admin" };

export const ROLE_DESCRIPTION: Record<MemberRole, string> = {
  viewer: "Sees servers, jobs, backups, restores and readiness. Cannot change anything and never sees a secret.",
  operator: "Also connects databases and files, runs and edits backup jobs, restores, runs recovery tests and downloads archives.",
  admin: "Everything, including servers, destinations, encryption keys and recovery keys, retention, notifications, members and the audit log.",
};

export function isMemberRole(value: unknown): value is MemberRole {
  return typeof value === "string" && (MEMBER_ROLES as readonly string[]).includes(value);
}

export function roleLabel(role: string | null | undefined): string {
  return isMemberRole(role) ? ROLE_LABEL[role] : "Unknown";
}

/** Whether a role is at least ``needed``. */
export function can(role: string | null | undefined, needed: MemberRole): boolean {
  const have = isMemberRole(role) ? RANK[role] : -1;
  return have >= RANK[needed];
}
