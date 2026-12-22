"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { PolicyOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function usePolicies() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.policies(orgId),
    queryFn: (): Promise<PolicyOut[]> => unwrap(api.GET("/api/v1/policies", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export type PolicyInput = { name: string; keep_last: number; keep_daily: number; keep_weekly: number; keep_monthly: number; max_age_days: number | null };

export function usePolicyActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.policies(orgId) });
  return {
    create: useMutation({ mutationFn: (body: PolicyInput) => unwrap(api.POST("/api/v1/policies", { body: { org_id: orgId, ...body } })), onSuccess: refresh }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: Partial<PolicyInput> }) => unwrap(api.PATCH("/api/v1/policies/{pid}", { params: { path: { pid: id } }, body })),
      onSuccess: refresh,
    }),
    remove: useMutation({ mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/policies/{pid}", { params: { path: { pid: id } } })), onSuccess: refresh }),
  };
}
