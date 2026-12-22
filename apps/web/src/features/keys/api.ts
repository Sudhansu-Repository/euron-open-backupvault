"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { KeyOut, RecoveryKeyOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useKeys() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.keys(orgId),
    queryFn: (): Promise<KeyOut[]> => unwrap(api.GET("/api/v1/keys", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export function useKeyActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.keys(orgId) });
  return {
    create: useMutation({
      mutationFn: (name: string) => unwrap(api.POST("/api/v1/keys", { body: { org_id: orgId, name } })),
      onSuccess: refresh,
    }),
    rotate: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/keys/{key_id}/rotate", { params: { path: { key_id: id } } })),
      onSuccess: refresh,
    }),
    exportKey: useMutation({
      mutationFn: (id: string): Promise<RecoveryKeyOut> => unwrap(api.POST("/api/v1/keys/{key_id}/export", { params: { path: { key_id: id } } })),
      onSuccess: refresh,
    }),
    verify: useMutation({
      mutationFn: ({ id, key }: { id: string; key: string }) =>
        unwrap(api.POST("/api/v1/keys/{key_id}/verify-custody", { params: { path: { key_id: id } }, body: { recovery_key: key } })),
      onSuccess: () => {
        refresh();
        void client.invalidateQueries({ queryKey: qk.jobs(orgId) });
        void client.invalidateQueries({ queryKey: qk.overview(orgId) });
      },
    }),
  };
}
