"use client";

import { FlaskConical } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime } from "@/lib/format";
import { useEvalConfigs, useEvalRuns, useHealth } from "@/lib/queries";
import type { EvalConfigInfo, EvalRunSummary } from "@/lib/types";

import { ComparisonChart } from "./comparison-chart";
import { configLabel, latestPerConfig, previousRun } from "./metrics";
import { RunDetails } from "./run-details";
import { RunEvaluation } from "./run-evaluation";
import { RunsTable } from "./runs-table";
import { StatCards } from "./stat-cards";

function NoRuns() {
  return (
    <Card className="items-center gap-3 py-12 text-center shadow-none">
      <FlaskConical aria-hidden className="size-8 text-muted-foreground" />
      <CardContent className="max-w-md space-y-2">
        <p className="font-medium">No evaluation runs yet</p>
        <p className="text-muted-foreground">
          Run one with the button above, or from the backend folder:
        </p>
        <code className="block rounded-md bg-muted px-3 py-2 text-xs">
          uv run python -m eval.run --config configs/hybrid_rerank.yaml
        </code>
      </CardContent>
    </Card>
  );
}

function Subtitle({
  latest,
  configs,
}: {
  latest: EvalRunSummary | undefined;
  configs: EvalConfigInfo[] | undefined;
}) {
  if (!latest) {
    return <>How well retrieval and answers hold up on a fixed set of test questions.</>;
  }
  return (
    <>
      Latest run: {configLabel(configs, latest.config_name)} on {latest.question_count} test
      questions, {formatDateTime(latest.created_at)}.
    </>
  );
}

export function EvalPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { data: health } = useHealth();
  const { data: configs } = useEvalConfigs();
  const { data: runs } = useEvalRuns();

  const latest = runs?.find((run) => run.status === "done");
  const selectedId = searchParams.get("run") ?? latest?.id ?? runs?.[0]?.id ?? null;
  const running = runs?.some((run) => run.status === "running") ?? false;
  const select = useCallback(
    (id: string) => router.replace(`${pathname}?run=${id}`, { scroll: false }),
    [router, pathname],
  );

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 lg:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight">Evaluation</h1>
            <p className="text-muted-foreground">
              <Subtitle latest={latest} configs={configs} />
            </p>
          </div>
          <RunEvaluation
            configs={configs}
            demoMode={health?.demo_mode ?? false}
            running={running}
            onStarted={select}
          />
        </div>

        {runs && runs.length === 0 ? (
          <NoRuns />
        ) : (
          <>
            {(!runs || latest) && (
              <StatCards
                run={latest}
                previous={latest && runs ? previousRun(runs, latest) : undefined}
              />
            )}
            {!runs || !configs ? (
              <Skeleton className="h-96 rounded-xl" />
            ) : (
              latest && <ComparisonChart runs={latestPerConfig(runs, configs)} configs={configs} />
            )}
            {runs ? (
              <RunsTable runs={runs} configs={configs} selectedId={selectedId} onSelect={select} />
            ) : (
              <Skeleton className="h-48 rounded-xl" />
            )}
            {selectedId && <RunDetails key={selectedId} runId={selectedId} configs={configs} />}
          </>
        )}
      </div>
    </div>
  );
}
