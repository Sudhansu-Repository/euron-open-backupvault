"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { InstallCommand, ServerOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useServers() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.servers(orgId),
    queryFn: (): Promise<ServerOut[]> => unwrap(api.GET("/api/v1/servers", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.some((s) => s.enrollment_pending || s.status === "pending") ? 3_000 : 15_000),
  });
}

export function useServerActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.servers(orgId) });
  return {
    create: useMutation({
      mutationFn: (body: { name: string; labels: string[] }) => unwrap(api.POST("/api/v1/servers", { body: { org_id: orgId, ...body } })),
      onSuccess: refresh,
    }),
    reenroll: useMutation({
      mutationFn: (id: string): Promise<InstallCommand> => unwrap(api.POST("/api/v1/servers/{server_id}/install-command", { params: { path: { server_id: id } } })),
      onSuccess: refresh,
    }),
    rename: useMutation({
      mutationFn: ({ id, name }: { id: string; name: string }) => unwrap(api.PATCH("/api/v1/servers/{server_id}", { params: { path: { server_id: id } }, body: { name } })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/servers/{server_id}", { params: { path: { server_id: id } } })),
      onSuccess: refresh,
    }),
  };
}
