"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { DocumentInfo, EvalRunSummary, Health } from "@/lib/types";

export const queryKeys = {
  health: ["health"] as const,
  documents: ["documents"] as const,
  conversations: ["conversations"] as const,
  conversation: (id: string) => ["conversation", id] as const,
  evalConfigs: ["eval", "configs"] as const,
  evalRuns: ["eval", "runs"] as const,
  evalRun: (id: string) => ["eval", "runs", id] as const,
};

const POLL_MS = 2000;

export function isBusy(document: DocumentInfo): boolean {
  return document.status === "queued" || document.status === "processing";
}

/** Whether this server takes uploads (assumed until /health says otherwise). */
export function canUpload(health: Health | undefined): boolean {
  return !health?.demo_mode || health.visitor_max_documents > 0;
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

export function useEvalConfigs() {
  return useQuery({ queryKey: queryKeys.evalConfigs, queryFn: api.evalConfigs, staleTime: Infinity });
}

function isRunning(run: EvalRunSummary | undefined): boolean {
  return run?.status === "running";
}

/** Eval runs, re-fetched every 2 seconds while one is in progress. */
export function useEvalRuns() {
  return useQuery({
    queryKey: queryKeys.evalRuns,
    queryFn: api.evalRuns,
    refetchInterval: (query) => (query.state.data?.some(isRunning) ? POLL_MS : false),
  });
}

export function useEvalRun(id: string | null) {
  return useQuery({
    queryKey: queryKeys.evalRun(id ?? ""),
    queryFn: () => api.evalRun(id ?? ""),
    enabled: id !== null,
    refetchInterval: (query) => (isRunning(query.state.data) ? POLL_MS : false),
  });
}
