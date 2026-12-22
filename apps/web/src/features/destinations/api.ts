"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { DestinationKind, DestinationOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useDestinations() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.destinations(orgId),
    queryFn: (): Promise<DestinationOut[]> => unwrap(api.GET("/api/v1/destinations", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export function useDestinationActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.destinations(orgId) });
  return {
    create: useMutation({
      mutationFn: (body: { name: string; kind: DestinationKind; config: Record<string, unknown>; secrets: Record<string, string> }) =>
        unwrap(api.POST("/api/v1/destinations", { body: { org_id: orgId, ...body } })),
      onSuccess: refresh,
    }),
    check: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/destinations/{did}/check", { params: { path: { did: id } } })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/destinations/{did}", { params: { path: { did: id } } })),
      onSuccess: refresh,
    }),
  };
}
