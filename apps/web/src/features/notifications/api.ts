"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useCurrentOrg } from "@/features/orgs/api";
import { api, unwrap } from "@/lib/api/client";
import type { ChannelOut, NotificationEventOut } from "@/lib/api/types";
import { qk, STALE } from "@/lib/query-keys";

export function useChannels() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.channels(orgId),
    queryFn: (): Promise<ChannelOut[]> => unwrap(api.GET("/api/v1/notifications/channels", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
  });
}

export function useNotificationEvents() {
  return useQuery({ queryKey: ["notification-events"], queryFn: (): Promise<string[]> => unwrap(api.GET("/api/v1/notifications/events")), staleTime: STALE.static });
}

export function useNotificationHistory() {
  const { orgId } = useCurrentOrg();
  return useQuery({
    queryKey: qk.notificationHistory(orgId),
    queryFn: (): Promise<NotificationEventOut[]> => unwrap(api.GET("/api/v1/notifications/history", { params: { query: { org_id: orgId } } })),
    enabled: !!orgId,
    staleTime: STALE.list,
    refetchInterval: 15_000,
  });
}

export function useChannelActions() {
  const client = useQueryClient();
  const { orgId } = useCurrentOrg();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: qk.channels(orgId) });
    void client.invalidateQueries({ queryKey: qk.notificationHistory(orgId) });
  };
  return {
    create: useMutation({
      mutationFn: (body: { name: string; kind: ChannelOut["kind"]; target: string; events: string[] }) => unwrap(api.POST("/api/v1/notifications/channels", { body: { org_id: orgId, ...body } })),
      onSuccess: refresh,
    }),
    toggle: useMutation({
      mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => unwrap(api.PATCH("/api/v1/notifications/channels/{cid}", { params: { path: { cid: id } }, body: { enabled } })),
      onSuccess: refresh,
    }),
    test: useMutation({ mutationFn: (id: string) => unwrap(api.POST("/api/v1/notifications/channels/{cid}/test", { params: { path: { cid: id } } })), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/notifications/channels/{cid}", { params: { path: { cid: id } } })), onSuccess: refresh }),
  };
}
