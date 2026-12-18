"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Play } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/queries";
import type { EvalConfigInfo } from "@/lib/types";

const DEFAULT_CONFIG = "hybrid_rerank";

function disabledReason(demoMode: boolean, running: boolean): string | null {
  if (demoMode) return "Evaluation runs are turned off in the public demo.";
  if (running) return "An evaluation is already running.";
  return null;
}

export function RunEvaluation({
  configs,
  demoMode,
  running,
  onStarted,
}: {
  configs: EvalConfigInfo[] | undefined;
  demoMode: boolean;
  running: boolean;
  onStarted: (runId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [config, setConfig] = useState(DEFAULT_CONFIG);
  const [retrievalOnly, setRetrievalOnly] = useState(false);
  const start = useMutation({
    mutationFn: () => api.startEvalRun({ config, retrieval_only: retrievalOnly }),
    onSuccess: (run) => {
      toast.success("Evaluation started", {
        description: `${run.question_count} questions. Results fill in as they finish.`,
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.evalRuns });
      onStarted(run.id);
    },
    onError: (error) => toast.error("Could not start the evaluation", { description: error.message }),
  });
  const reason = disabledReason(demoMode, running);
  const button = (
    <Button onClick={() => start.mutate()} disabled={reason !== null || start.isPending}>
      {start.isPending ? <Loader2 aria-hidden className="animate-spin" /> : <Play aria-hidden />}
      Run evaluation
    </Button>
  );

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Select value={config} onValueChange={setConfig} disabled={demoMode}>
        <SelectTrigger aria-label="Config to evaluate" className="w-60">
          <SelectValue placeholder="Choose a config" />
        </SelectTrigger>
        <SelectContent>
          {configs?.map((option) => (
            <SelectItem key={option.name} value={option.name}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <label className="flex items-center gap-2 text-sm text-muted-foreground">
        <Checkbox
          checked={retrievalOnly}
          onCheckedChange={(checked) => setRetrievalOnly(checked === true)}
          disabled={demoMode}
        />
        Retrieval only
      </label>
      {reason ? (
        <Tooltip>
          <TooltipTrigger asChild>
            <span tabIndex={0}>{button}</span>
          </TooltipTrigger>
          <TooltipContent>{reason}</TooltipContent>
        </Tooltip>
      ) : (
        button
      )}
    </div>
  );
}
