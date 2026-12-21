import { CircleAlert, CircleCheck, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatDateTime } from "@/lib/format";
import type { EvalConfigInfo, EvalRunSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

import { configLabel, isRetrievalOnly, METRICS, metricValue, type MetricDef } from "./metrics";

const COLUMNS: { metric: MetricDef; header: string; className?: string }[] = [
  { metric: METRICS.hit_rate, header: "Hit rate" },
  { metric: METRICS.hit_rate_everyday, header: "Everyday", className: "hidden sm:table-cell" },
  { metric: METRICS.mrr, header: "MRR", className: "hidden sm:table-cell" },
  { metric: METRICS.correctness, header: "Correct", className: "hidden md:table-cell" },
  { metric: METRICS.faithfulness, header: "Faithful", className: "hidden md:table-cell" },
  { metric: METRICS.refusal_accuracy, header: "Refusal", className: "hidden lg:table-cell" },
  { metric: METRICS.latency_p95_ms, header: "p95", className: "hidden lg:table-cell" },
];

function RunStatus({ run }: { run: EvalRunSummary }) {
  if (run.status === "running") {
    const done = run.question_count ? run.completed_count / run.question_count : 0;
    return (
      <div className="flex min-w-24 flex-col gap-1">
        <span className="inline-flex items-center gap-1 text-xs text-blue-700 dark:text-blue-300">
          <Loader2 aria-hidden className="size-3 animate-spin" />
          {run.completed_count}/{run.question_count}
        </span>
        <Progress value={done * 100} aria-label="Evaluation progress" className="h-1" />
      </div>
    );
  }
  if (run.status === "failed") {
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <span tabIndex={0} className="inline-flex items-center gap-1 text-xs text-red-700 dark:text-red-400">
            <CircleAlert aria-hidden className="size-3.5" />
            Failed
          </span>
        </TooltipTrigger>
        <TooltipContent className="max-w-72">{run.error ?? "The run stopped."}</TooltipContent>
      </Tooltip>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <CircleCheck aria-hidden className="size-3.5 text-emerald-700 dark:text-emerald-400" />
      Done
    </span>
  );
}

export function RunsTable({
  runs,
  configs,
  selectedId,
  onSelect,
}: {
  runs: EvalRunSummary[];
  configs: EvalConfigInfo[] | undefined;
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <Card className="gap-0 pb-0 shadow-none">
      <CardHeader className="pb-4">
        <CardTitle>Runs</CardTitle>
        <CardDescription>Select a run to see how each question fared.</CardDescription>
      </CardHeader>
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Config</TableHead>
              <TableHead className="hidden sm:table-cell">Started</TableHead>
              {COLUMNS.map((column) => (
                <TableHead key={column.metric.key} className={cn("text-right", column.className)}>
                  {column.header}
                </TableHead>
              ))}
              <TableHead className="pr-6">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {runs.map((run) => {
              const selected = run.id === selectedId;
              return (
                <TableRow
                  key={run.id}
                  data-state={selected ? "selected" : undefined}
                  className="cursor-pointer"
                  onClick={() => onSelect(run.id)}
                >
                  <TableCell className="pl-6 whitespace-normal">
                    <button
                      type="button"
                      aria-pressed={selected}
                      onClick={(event) => {
                        event.stopPropagation();
                        onSelect(run.id);
                      }}
                      className="text-left font-medium hover:underline"
                    >
                      {configLabel(configs, run.config_name)}
                    </button>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                      <span>{run.question_count} questions</span>
                      {isRetrievalOnly(run) && (
                        <Badge variant="outline" className="px-1.5 py-0 text-[11px] font-normal">
                          Retrieval only
                        </Badge>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground sm:table-cell">
                    {formatDateTime(run.created_at)}
                  </TableCell>
                  {COLUMNS.map(({ metric, className }) => {
                    const value = run.status === "done" ? metricValue(run, metric.key) : null;
                    return (
                      <TableCell key={metric.key} className={cn("text-right tabular-nums", className)}>
                        {value === null ? <span className="text-muted-foreground">—</span> : metric.format(value)}
                      </TableCell>
                    );
                  })}
                  <TableCell className="pr-6">
                    <RunStatus run={run} />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
