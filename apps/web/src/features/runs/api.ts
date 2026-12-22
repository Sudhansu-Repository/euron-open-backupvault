"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { EntriesOut, RunDetail, RunOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export interface RunFilters {
  job_id?: string;
  status?: string;
}

export function useRuns(filters: RunFilters = {}, limit = 25) {
  const { orgId } = useCurrentOrg();
  return useInfiniteQuery({
    queryKey: qk.runs(orgId, { ...filters, limit }),
    queryFn: ({ pageParam }) =>
      unwrap(api.GET("/api/v1/runs", { params: { query: { org_id: orgId, job_id: filters.job_id || undefined, status: filters.status || undefined, cursor: pageParam || undefined, limit } } })),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: !!orgId,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data?.pages.some((p) => p.items.some((r: RunOut) => r.status === "queued" || r.status === "running")) ? 3_000 : 20_000),
  });
}

export function useRun(id: string) {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.run(orgId, id),
    queryFn: (): Promise<RunDetail> => unwrap(api.GET("/api/v1/runs/{rid}", { params: { path: { rid: id } } })),
    enabled: !!orgId && !!id,
    staleTime: STALE.live,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running" || q.state.data.artifacts.some((a) => a.status === "available")) ? 3_000 : 20_000),
  });
}

export function useRunEntries(id: string, q: string, enabled: boolean) {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.runEntries(orgId, id, q),
    queryFn: (): Promise<EntriesOut> => unwrap(api.GET("/api/v1/runs/{rid}/entries", { params: { path: { rid: id }, query: { q, limit: 200 } } })),
    enabled: !!orgId && enabled,
    staleTime: STALE.detail,
  });
}

export function useRunActions(id: string) {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: qk.run(orgId, id) });
    void client.invalidateQueries({ queryKey: ["o", orgId, "runs"] });
    void client.invalidateQueries({ queryKey: qk.jobs(orgId) });
  };
  return {
    protect: useMutation({ mutationFn: (protectedFlag: boolean) => unwrap(api.POST("/api/v1/runs/{rid}/protect", { params: { path: { rid: id } }, body: { protected: protectedFlag } })), onSuccess: refresh }),
    verify: useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/runs/{rid}/verify", { params: { path: { rid: id } } })), onSuccess: refresh }),
    cancel: useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/runs/{rid}/cancel", { params: { path: { rid: id } } })), onSuccess: refresh }),
    remove: useMutation({ mutationFn: () => unwrap(api.DELETE("/api/v1/runs/{rid}", { params: { path: { rid: id } } })), onSuccess: refresh }),
  };
}
