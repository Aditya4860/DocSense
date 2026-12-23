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
  /** Drawn hatched in the colour of the config it adds restatement to. */
  textured: boolean;
}

type Row = { metric: string; format: (value: number) => string } & Record<string, unknown>;

const TICKS = [0, 0.25, 0.5, 0.75, 1];

function hatchId(series: Series): string {
  return `hatch-${series.name}`;
}

function barFill(series: Series): string {
  return series.textured ? `url(#${hatchId(series)})` : series.color;
}

function Swatch({ series }: { series: Series | undefined }) {
  const background = series?.textured
    ? `repeating-linear-gradient(135deg, ${series.color} 0 3px, var(--card) 3px 5px)`
    : series?.color;
  return <span aria-hidden className="size-2.5 shrink-0 rounded-[3px]" style={{ background }} />;
}

/** A 45° hatch in the series colour, striped with the card surface. */
function Hatch({ series }: { series: Series }) {
  return (
    <pattern
      id={hatchId(series)}
      width={6}
      height={6}
      patternUnits="userSpaceOnUse"
      patternTransform="rotate(45)"
    >
      <rect width={6} height={6} fill={series.color} />
      <rect width={2.5} height={6} fill="var(--card)" />
    </pattern>
  );
}

function ChartTooltip({ active, payload, label, series }: TooltipContentProps & { series: Series[] }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as Row;
  return (
    <div className="min-w-48 rounded-lg border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="mb-1.5 font-medium">{label}</p>
      <ul className="space-y-1">
        {payload.map((entry) => (
          <li key={String(entry.dataKey)} className="flex items-center gap-2">
            <Swatch series={series.find((s) => s.name === entry.dataKey)} />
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
          <Swatch series={s} />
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

/**
 * One series per run. Colours follow each config's place among the charted configs, so a config
 * without runs yet repaints nothing; one that adds restatement to a charted config takes that
 * config's colour, hatched, rather than a hue of its own.
 */
function chartSeries(runs: EvalRunSummary[], configs: EvalConfigInfo[]): Series[] {
  const charted = configs.filter((config) => runs.some((run) => run.config_name === config.name));
  const isCharted = (name: string | null) => charted.some((config) => config.name === name);
  const own = charted.filter((config) => !isCharted(config.restates));
  return runs.map((run) => {
    const config = charted.find((c) => c.name === run.config_name);
    const base = config?.restates && isCharted(config.restates) ? config.restates : run.config_name;
    return {
      name: run.config_name,
      label: config?.label ?? run.config_name,
      color: seriesColor(own.findIndex((c) => c.name === base)),
      textured: base !== run.config_name,
    };
  });
}

/** Grouped bars: one group per metric, one bar per config's newest finished run. */
export function ComparisonChart({
  runs,
  configs,
}: {
  runs: EvalRunSummary[];
  configs: EvalConfigInfo[];
}) {
  const series = chartSeries(runs, configs);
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
              <defs>
                {series.filter((s) => s.textured).map((s) => (
                  <Hatch key={s.name} series={s} />
                ))}
              </defs>
              <Tooltip
                content={(props) => <ChartTooltip {...props} series={series} />}
                cursor={{ fill: "var(--muted)", opacity: 0.6 }}
              />
              {series.map((s) => (
                <Bar
                  key={s.name}
                  dataKey={s.name}
                  name={s.label}
                  fill={barFill(s)}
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
