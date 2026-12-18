"use client";

import { useQuery } from "@tanstack/react-query";

import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { DependencyState } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATE_LABEL: Record<DependencyState, string> = {
  ok: "OK",
  unreachable: "Unreachable",
  not_configured: "Not configured",
};

function StatusRow({ label, state }: { label: string; state: DependencyState }) {
  return (
    <div className="flex items-center justify-between gap-6">
      <span className="text-muted-foreground">{label}</span>
      <span className="flex items-center gap-2 font-medium">
        <span
          aria-hidden
          className={cn(
            "size-2 rounded-full",
            state === "ok" && "bg-emerald-500",
            state === "unreachable" && "bg-red-500",
            state === "not_configured" && "bg-amber-500",
          )}
        />
        {STATE_LABEL[state]}
      </span>
    </div>
  );
}

export function BackendStatus() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 30_000 });

  if (health.isPending) {
    return (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-full" />
      </div>
    );
  }

  if (health.isError) {
    return <StatusRow label="Backend" state="unreachable" />;
  }

  return (
    <div className="space-y-3">
      <StatusRow label="Backend" state="ok" />
      <StatusRow label="Vector store" state={health.data.qdrant} />
      <StatusRow label="LLM" state={health.data.llm} />
    </div>
  );
}
