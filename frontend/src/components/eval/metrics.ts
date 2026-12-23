import { formatDuration, formatPercent } from "@/lib/format";
import type { EvalConfigInfo, EvalMetricKey, EvalRunSummary } from "@/lib/types";

export interface MetricDef {
  key: EvalMetricKey;
  label: string;
  hint: string;
  format: (value: number) => string;
  /** How to show a change: points for rates, plain for MRR, a duration for latency. */
  formatDelta: (delta: number) => string;
  higherIsBetter: boolean;
}

const signed = (text: string, delta: number) => `${delta > 0 ? "+" : delta < 0 ? "−" : "±"}${text}`;

const rate = (key: EvalMetricKey, label: string, hint: string): MetricDef => ({
  key,
  label,
  hint,
  format: formatPercent,
  formatDelta: (delta) => signed(`${Math.abs(delta * 100).toFixed(1)} pts`, delta),
  higherIsBetter: true,
});

export const METRICS: Record<
  | "hit_rate"
  | "hit_rate_everyday"
  | "mrr"
  | "faithfulness"
  | "correctness"
  | "refusal_accuracy"
  | "latency_p95_ms",
  MetricDef
> = {
  hit_rate: rate(
    "hit_rate",
    "Hit rate",
    "Share of answerable questions, in the documents' own wording, whose source page is among the retrieved chunks.",
  ),
  hit_rate_everyday: rate(
    "hit_rate_everyday",
    "Everyday hit rate",
    "Hit rate on the test questions reworded in plain language, as someone who hasn't read the documents would ask.",
  ),
  mrr: {
    key: "mrr",
    label: "MRR",
    hint: "Mean reciprocal rank, in the documents' own wording: 1 when the source page comes first, ½ when second, and so on.",
    format: (value) => value.toFixed(2),
    formatDelta: (delta) => signed(Math.abs(delta).toFixed(2), delta),
    higherIsBetter: true,
  },
  faithfulness: rate(
    "faithfulness",
    "Faithfulness",
    "How fully the answer's claims are backed by the retrieved sources, graded by an LLM judge.",
  ),
  correctness: rate(
    "correctness",
    "Answer correctness",
    "Agreement with the reference answer, graded by an LLM judge. Declining an answerable question scores 0.",
  ),
  refusal_accuracy: rate(
    "refusal_accuracy",
    "Refusal accuracy",
    "Share of questions where the system rightly answered, or rightly said the documents don't cover it.",
  ),
  latency_p95_ms: {
    key: "latency_p95_ms",
    label: "p95 latency",
    hint: "95th percentile time from question to finished answer (retrieval only when no LLM ran).",
    format: formatDuration,
    formatDelta: (delta) => signed(formatDuration(Math.abs(delta)), delta),
    higherIsBetter: false,
  },
};

export const STAT_METRICS = [
  METRICS.hit_rate,
  METRICS.mrr,
  METRICS.faithfulness,
  METRICS.correctness,
  METRICS.refusal_accuracy,
  METRICS.latency_p95_ms,
];

/** Scores on a 0–1 scale, compared across configs in the chart. */
export const CHART_METRICS = [
  METRICS.hit_rate,
  METRICS.hit_rate_everyday,
  METRICS.mrr,
  METRICS.correctness,
  METRICS.faithfulness,
  METRICS.refusal_accuracy,
];

export function metricLabel(metric: MetricDef, topK: number): string {
  if (metric.key === "hit_rate") return `Hit rate @${topK}`;
  if (metric.key === "hit_rate_everyday") return `Everyday hit rate @${topK}`;
  return metric.label;
}

/** Axis label: drops the leading word of "Answer correctness". */
export function shortMetricLabel(metric: MetricDef, topK: number): string {
  return metric.key === "correctness" ? "Correctness" : metricLabel(metric, topK);
}

export function metricValue(run: EvalRunSummary, key: EvalMetricKey): number | null {
  return run.metrics[key] ?? null;
}

const SERIES_SLOTS = 8;

/**
 * A config's chart colour follows its position among the charted configs, never its rank.
 * Hues are never reused: configs past the eighth share a neutral grey.
 */
export function seriesColor(slot: number): string {
  return slot < SERIES_SLOTS ? `var(--chart-${slot + 1})` : "var(--muted-foreground)";
}

export function configLabel(configs: EvalConfigInfo[] | undefined, name: string): string {
  return configs?.find((config) => config.name === name)?.label ?? name;
}

export function isRetrievalOnly(run: EvalRunSummary): boolean {
  return !run.config.llm;
}

/** The newest finished run of each config, in config order. */
export function latestPerConfig(
  runs: EvalRunSummary[],
  configs: EvalConfigInfo[],
): EvalRunSummary[] {
  return configs.flatMap((config) => {
    const run = runs.find((r) => r.config_name === config.name && r.status === "done");
    return run ? [run] : [];
  });
}

/** The finished run before `run` that was measured the same way, to compare against. */
export function previousRun(
  runs: EvalRunSummary[],
  run: EvalRunSummary,
): EvalRunSummary | undefined {
  const index = runs.findIndex((r) => r.id === run.id);
  return runs.slice(index + 1).find((r) => r.status === "done" && measuredAlike(r, run));
}

/** Same config, same number of questions, and both judged or both retrieval-only. */
function measuredAlike(a: EvalRunSummary, b: EvalRunSummary): boolean {
  return (
    a.config_name === b.config_name &&
    a.question_count === b.question_count &&
    Boolean(a.config.llm) === Boolean(b.config.llm)
  );
}
