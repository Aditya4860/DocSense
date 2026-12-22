import { CircleAlert, CircleCheck, Clock, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

const STYLES = {
  queued: "border-zinc-300 bg-zinc-100 text-zinc-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
  processing: "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-500/30 dark:bg-blue-500/10 dark:text-blue-300",
  ready: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300",
  failed: "border-red-200 bg-red-50 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300",
} as const;

const ICONS = {
  queued: <Clock aria-hidden />,
  processing: <Loader2 aria-hidden className="animate-spin" />,
  ready: <CircleCheck aria-hidden />,
  failed: <CircleAlert aria-hidden />,
} as const;

const LABELS = { queued: "Queued", processing: "Processing", ready: "Ready", failed: "Failed" } as const;

function label(document: DocumentInfo): string {
  if (document.status === "processing" && document.progress > 0) {
    return `${LABELS.processing} ${Math.floor(document.progress * 100)}%`;
  }
  return LABELS[document.status];
}

export function StatusBadge({ document }: { document: DocumentInfo }) {
  const badge = (
    <Badge variant="outline" className={cn("gap-1", STYLES[document.status])}>
      {ICONS[document.status]}
      <span className="tabular-nums">{label(document)}</span>
    </Badge>
  );
  if (document.status !== "failed" || !document.error) return badge;
  return (
    <div className="flex min-w-0 flex-col items-start gap-1">
      <Tooltip>
        <TooltipTrigger asChild>
          <span tabIndex={0}>{badge}</span>
        </TooltipTrigger>
        <TooltipContent className="max-w-72">{document.error}</TooltipContent>
      </Tooltip>
      <span className="max-w-56 truncate text-xs text-red-700 dark:text-red-300">{document.error}</span>
    </div>
  );
}
