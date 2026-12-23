"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvalConfigInfo, EvalRunSummary } from "@/lib/types";

import { CHART_METRICS, metricValue, seriesColor, shortMetricLabel } from "./metrics";

interface Series {
  name: string;
  label: string;
  color: string;
}

type Row = { metric: string; format: (value: number) => string } & Record<string, unknown>;

const TICKS = [0, 0.25, 0.5, 0.75, 1];

function ChartTooltip({ active, payload, label }: TooltipContentProps) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as Row;
  return (
    <div className="min-w-48 rounded-lg border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="mb-1.5 font-medium">{label}</p>
      <ul className="space-y-1">
        {payload.map((entry) => (
          <li key={String(entry.dataKey)} className="flex items-center gap-2">
            <span aria-hidden className="h-0.5 w-3 rounded-full" style={{ background: entry.color }} />
            <span className="font-semibold tabular-nums">
              {typeof entry.value === "number" ? row.format(entry.value) : "—"}
            </span>
            <span className="text-muted-foreground">{entry.name}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Legend({ series }: { series: Series[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
      {series.map((s) => (
        <li key={s.name} className="flex items-center gap-1.5">
          <span aria-hidden className="size-2.5 rounded-[3px]" style={{ background: s.color }} />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

/** Whether the runs differ in question count or in the models that answered and judged. */
function mixedSetups(runs: EvalRunSummary[]): boolean {
  const sizes = new Set(runs.map((run) => run.question_count));
  const models = new Set(
    runs.filter((run) => run.config.llm).map((run) => `${run.config.llm} ${run.config.judge}`),
  );
  return sizes.size > 1 || models.size > 1;
}

/** Grouped bars: one group per metric, one bar per config's newest finished run. */
export function ComparisonChart({
  runs,
  configs,
}: {
  runs: EvalRunSummary[];
  configs: EvalConfigInfo[];
}) {
  // Colours follow each config's place among the configs that have runs, so a config added
  // without runs yet doesn't repaint the others or push one past the palette.
  const charted = configs.filter((config) => runs.some((run) => run.config_name === config.name));
  const series: Series[] = runs.map((run) => {
    const slot = charted.findIndex((config) => config.name === run.config_name);
    return { name: run.config_name, label: charted[slot]?.label ?? run.config_name, color: seriesColor(slot) };
  });
  const topK = runs[0]?.config.top_k ?? 5;
  const measured = CHART_METRICS.filter((metric) =>
    runs.some((run) => metricValue(run, metric.key) !== null),
  );
  const rows: Row[] = measured.map((metric) => ({
    metric: shortMetricLabel(metric, topK),
    format: metric.format,
    ...Object.fromEntries(runs.map((run) => [run.config_name, metricValue(run, metric.key)])),
  }));

  return (
    <Card className="shadow-none">
      <CardHeader>
        <CardTitle>Configs compared</CardTitle>
        <CardDescription>
          Newest finished run of each config. Scores run from 0 to 1; higher is better.
          Retrieval-only runs have no judge scores, and any refusals in them come from the
          reranker score check alone.
          {mixedSetups(runs) &&
            " These runs differ in question count or models, so compare them with care: the Runs table and each run's details show both."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Legend series={series} />
        <div className="-mx-2 overflow-x-auto px-2">
          <div className="h-72 min-w-[520px]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={rows}
              barGap={2}
              barCategoryGap="18%"
              margin={{ top: 4, right: 4, bottom: 0, left: -16 }}
            >
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis
                dataKey="metric"
                tickLine={false}
                axisLine={{ stroke: "var(--chart-axis)" }}
                tick={{ fill: "var(--muted-foreground)", fontSize: 12 }}
                interval={0}
              />
              <YAxis
                domain={[0, 1]}
                ticks={TICKS}
                tickLine={false}
                axisLine={false}
                tick={{ fill: "var(--muted-foreground)", fontSize: 12 }}
                tickFormatter={(value: number) => value.toFixed(2)}
              />
              <Tooltip
                content={ChartTooltip}
                cursor={{ fill: "var(--muted)", opacity: 0.6 }}
              />
              {series.map((s) => (
                <Bar
                  key={s.name}
                  dataKey={s.name}
                  name={s.label}
                  fill={s.color}
                  radius={[4, 4, 0, 0]}
                  maxBarSize={24}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
