"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { AuditEntryOut, SystemOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useAudit(action: string, enabled: boolean) {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.audit(orgId, { action }),
    queryFn: async (): Promise<AuditEntryOut[]> =>
      (await unwrap(api.GET("/api/v1/audit", { params: { query: { org_id: orgId, action: action || undefined, limit: 100 } } }))).items,
    enabled: !!orgId && enabled,
    staleTime: STALE.list,
  });
}

export function useRenameOrg() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  return useMutation({
    mutationFn: (name: string) => unwrap(api.PATCH("/api/v1/orgs/{org_id}", { params: { path: { org_id: orgId } }, body: { name } })),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.orgs }),
  });
}

export function useSystem() {
  return useQuery({
    queryKey: qk.system,
    queryFn: (): Promise<SystemOut> => unwrap(api.GET("/api/v1/system")),
    staleTime: STALE.list,
    refetchInterval: 15_000,
  });
}
