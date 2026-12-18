import { Check, ChevronRight, Loader2 } from "lucide-react";
import { Fragment } from "react";

import type { PipelineStep } from "@/lib/types";
import { cn } from "@/lib/utils";

const LABELS: Record<PipelineStep, string> = {
  rewriting: "Rewriting query",
  searching: "Searching",
  reranking: "Reranking",
  writing: "Writing answer",
};

export function StepIndicator({ steps }: { steps: PipelineStep[] }) {
  const shown: PipelineStep[] = steps.length > 0 ? steps : ["searching"];
  return (
    <ol aria-live="polite" className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      {shown.map((step, index) => {
        const current = index === shown.length - 1;
        return (
          <Fragment key={step}>
            {index > 0 ? <ChevronRight aria-hidden className="size-3 opacity-50" /> : null}
            <li className={cn("flex items-center gap-1", current && "font-medium text-foreground")}>
              {current ? (
                <Loader2 aria-hidden className="size-3 animate-spin text-primary" />
              ) : (
                <Check aria-hidden className="size-3 text-primary" />
              )}
              {LABELS[step]}
            </li>
          </Fragment>
        );
      })}
    </ol>
  );
}
