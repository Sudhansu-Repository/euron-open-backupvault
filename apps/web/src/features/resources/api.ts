"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { ConnectionOut, SourceOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useConnections() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.connections(orgId),
    queryFn: (): Promise<ConnectionOut[]> => unwrap(api.GET("/api/v1/connections", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export type ConnectionInput = {
  server_id: string;
  name: string;
  engine: ConnectionOut["engine"];
  host: string;
  port: number;
  database: string;
  username: string;
  password: string;
  path: string;
  tls: boolean;
};

export function useConnectionActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.connections(orgId) });
  return {
    create: useMutation({
      mutationFn: (body: ConnectionInput) => unwrap(api.POST("/api/v1/connections", { body: { org_id: orgId, ...body } })),
      onSuccess: refresh,
    }),
    check: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/connections/{cid}/check", { params: { path: { cid: id } } })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/connections/{cid}", { params: { path: { cid: id } } })),
      onSuccess: refresh,
    }),
  };
}

export function useSources() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.sources(orgId),
    queryFn: (): Promise<SourceOut[]> => unwrap(api.GET("/api/v1/sources", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export function useSourceActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => void client.invalidateQueries({ queryKey: qk.sources(orgId) });
  return {
    create: useMutation({
      mutationFn: (body: { server_id: string; name: string; paths: string[]; include: string[]; exclude: string[]; follow_symlinks: boolean }) =>
        unwrap(api.POST("/api/v1/sources", { body: { org_id: orgId, ...body } })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/sources/{sid}", { params: { path: { sid: id } } })),
      onSuccess: refresh,
    }),
  };
}
