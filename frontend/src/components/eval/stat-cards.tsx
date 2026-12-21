import { ArrowDownRight, ArrowUpRight, Info, Minus } from "lucide-react";

import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { EvalRunSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

import { metricLabel, metricValue, STAT_METRICS, type MetricDef } from "./metrics";

const GOOD = "text-emerald-700 dark:text-emerald-400";
const BAD = "text-red-700 dark:text-red-400";

function Delta({ metric, value, before }: { metric: MetricDef; value: number; before: number }) {
  const delta = value - before;
  const steady = Math.abs(delta) < 1e-9;
  const better = metric.higherIsBetter ? delta > 0 : delta < 0;
  const Icon = steady ? Minus : delta > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <p className="flex items-center gap-1 text-xs text-muted-foreground">
      <span className={cn("inline-flex items-center gap-0.5 font-medium", !steady && (better ? GOOD : BAD))}>
        <Icon aria-hidden className="size-3.5" />
        {steady ? "No change" : metric.formatDelta(delta)}
        <span className="sr-only">{steady ? "" : better ? "(better)" : "(worse)"}</span>
      </span>
      vs previous run
    </p>
  );
}

function StatCard({
  metric,
  run,
  previous,
}: {
  metric: MetricDef;
  run: EvalRunSummary;
  previous: EvalRunSummary | undefined;
}) {
  const value = metricValue(run, metric.key);
  const before = previous ? metricValue(previous, metric.key) : null;
  const label = metricLabel(metric, run.config.top_k);
  return (
    <Card className="gap-2 p-4 shadow-none">
      <div className="flex items-center gap-1 text-muted-foreground">
        <span className="text-xs font-medium">{label}</span>
        <Tooltip>
          <TooltipTrigger asChild>
            <button type="button" aria-label={`About ${label}`} className="rounded-sm">
              <Info aria-hidden className="size-3.5" />
            </button>
          </TooltipTrigger>
          <TooltipContent className="max-w-64">{metric.hint}</TooltipContent>
        </Tooltip>
      </div>
      <p className="text-2xl font-semibold tracking-tight">
        {value === null ? <span className="text-muted-foreground">—</span> : metric.format(value)}
      </p>
      {value === null ? (
        <p className="text-xs text-muted-foreground">Not measured in this run</p>
      ) : before === null ? (
        <p className="text-xs text-muted-foreground">No earlier run measured the same way</p>
      ) : (
        <Delta metric={metric} value={value} before={before} />
      )}
    </Card>
  );
}

export function StatCards({
  run,
  previous,
}: {
  run: EvalRunSummary | undefined;
  previous: EvalRunSummary | undefined;
}) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {STAT_METRICS.map((metric) =>
        run ? (
          <StatCard key={metric.key} metric={metric} run={run} previous={previous} />
        ) : (
          <Skeleton key={metric.key} className="h-[106px] rounded-xl" />
        ),
      )}
    </div>
  );
}
