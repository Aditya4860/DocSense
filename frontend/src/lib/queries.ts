"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { DocumentInfo } from "@/lib/types";

export const queryKeys = {
  health: ["health"] as const,
  documents: ["documents"] as const,
  conversations: ["conversations"] as const,
  conversation: (id: string) => ["conversation", id] as const,
};

const POLL_MS = 2000;

export function isBusy(document: DocumentInfo): boolean {
  return document.status === "queued" || document.status === "processing";
}

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health, queryFn: api.health, staleTime: 30_000 });
}

/** Documents, re-fetched every 2 seconds while any of them is still being ingested. */
export function useDocuments() {
  return useQuery({
    queryKey: queryKeys.documents,
    queryFn: api.documents,
    refetchInterval: (query) => (query.state.data?.some(isBusy) ? POLL_MS : false),
  });
}

export function useConversations() {
  return useQuery({ queryKey: queryKeys.conversations, queryFn: api.conversations });
}
