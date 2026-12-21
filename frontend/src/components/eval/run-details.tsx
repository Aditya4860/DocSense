"use client";

import { ChevronDown, CircleCheck, CircleMinus, CircleX } from "lucide-react";
import { useState } from "react";

import { SegmentedControl } from "@/components/segmented-control";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { documentTitle, formatDateTime, formatDuration } from "@/lib/format";
import { useEvalRun } from "@/lib/queries";
import type { EvalConfigInfo, EvalQuestionResult, RetrievedPage } from "@/lib/types";
import { cn } from "@/lib/utils";

import { configLabel } from "./metrics";

type Filter = "all" | "passed" | "failed";

const OUTCOME = {
  passed: { icon: CircleCheck, label: "Passed", className: "text-emerald-700 dark:text-emerald-400" },
  failed: { icon: CircleX, label: "Failed", className: "text-red-700 dark:text-red-400" },
  unscored: { icon: CircleMinus, label: "Not scored", className: "text-muted-foreground" },
} as const;

function outcomeOf(result: EvalQuestionResult) {
  if (result.passed === null) return OUTCOME.unscored;
  return result.passed ? OUTCOME.passed : OUTCOME.failed;
}

function PageChip({ page, result }: { page: RetrievedPage; result: EvalQuestionResult }) {
  const expected = page.document === result.expected_document && page.page === result.expected_page;
  const otherDocument = result.expected_document !== null && page.document !== result.expected_document;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className={cn(
            "inline-flex h-5 items-center rounded-full border px-1.5 text-[11px] tabular-nums",
            expected
              ? "border-primary bg-primary text-primary-foreground"
              : otherDocument
                ? "border-dashed text-muted-foreground"
                : "bg-muted text-foreground",
          )}
        >
          p.{page.page}
          {expected && <span className="sr-only"> (expected page)</span>}
        </span>
      </TooltipTrigger>
      <TooltipContent>
        {documentTitle(page.document)}, page {page.page} · score {page.score.toFixed(2)}
      </TooltipContent>
    </Tooltip>
  );
}

function Expected({ result }: { result: EvalQuestionResult }) {
  if (!result.answerable) {
    return <span>Not covered by the documents: should be declined</span>;
  }
  return (
    <span>
      {result.wording === "everyday" && "Everyday wording · "}
      Expected {documentTitle(result.expected_document ?? "")}, p.{result.expected_page}
    </span>
  );
}

const wholePercent = (fraction: number) => `${Math.round(fraction * 100)}%`;

function Verdict({ result }: { result: EvalQuestionResult }) {
  if (result.refused) return <p>Declined</p>;
  if (!result.answerable && result.refused === null) {
    return <p className="text-muted-foreground">No decision</p>;
  }
  if (!result.answerable) return <p>Not declined</p>;
  if (result.correctness === null) return <p className="text-muted-foreground">Not judged</p>;
  return (
    <>
      <p className="tabular-nums">Correct {wholePercent(result.correctness)}</p>
      {result.faithfulness !== null && (
        <p className="text-muted-foreground tabular-nums">
          Faithful {wholePercent(result.faithfulness)}
        </p>
      )}
    </>
  );
}

function ResultRow({ result }: { result: EvalQuestionResult }) {
  const [open, setOpen] = useState(false);
  const outcome = outcomeOf(result);
  const Icon = outcome.icon;
  const hasDetails = result.answer !== null || result.judge_note !== null;
  return (
    <li className="border-b last:border-b-0">
      <div className="grid grid-cols-[1.25rem_1fr] gap-x-3 gap-y-2 px-6 py-3 md:grid-cols-[1.25rem_minmax(0,1fr)_11rem_9rem]">
        <Icon aria-label={outcome.label} className={cn("mt-0.5 size-4", outcome.className)} />
        <div className="min-w-0 space-y-1">
          <p className="font-medium">{result.question}</p>
          <p className="text-xs text-muted-foreground">
            <Expected result={result} />
          </p>
          {hasDetails && (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
              className="inline-flex items-center gap-1 text-xs text-primary hover:underline"
            >
              <ChevronDown aria-hidden className={cn("size-3.5 transition-transform", open && "rotate-180")} />
              {open ? "Hide answer" : "Show answer"}
            </button>
          )}
        </div>
        <div className="col-start-2 flex flex-wrap content-start gap-1 md:col-start-auto">
          {result.retrieved.map((page, i) => (
            <PageChip key={`${page.document}:${page.page}:${i}`} page={page} result={result} />
          ))}
        </div>
        <div className="col-start-2 space-y-0.5 text-xs md:col-start-auto md:text-right">
          <Verdict result={result} />
          <p className="text-muted-foreground tabular-nums">{formatDuration(result.latency_ms)}</p>
        </div>
        {open && (
          <div className="col-start-2 space-y-2 rounded-lg bg-muted/60 p-3 text-xs md:col-span-3">
            {result.answer !== null && <p className="whitespace-pre-wrap">{result.answer}</p>}
            {result.judge_note && (
              <p className="text-muted-foreground">
                <span className="font-medium text-foreground">Judge: </span>
                {result.judge_note}
              </p>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

export function RunDetails({
  runId,
  configs,
}: {
  runId: string;
  configs: EvalConfigInfo[] | undefined;
}) {
  const { data: run, isPending } = useEvalRun(runId);
  const [filter, setFilter] = useState<Filter>("all");

  if (isPending || !run) {
    return <Skeleton className="h-64 rounded-xl" />;
  }
  const passed = run.results.filter((r) => r.passed === true);
  const failed = run.results.filter((r) => r.passed === false);
  const shown = filter === "passed" ? passed : filter === "failed" ? failed : run.results;
  const model = run.config.llm ? `answers by ${run.config.llm}, judged by ${run.config.judge}` : "retrieval only";
  // Vector search only embeds the question, so the synonym list never applies there.
  const expanded = run.config.synonyms === true && run.config.retrieval_mode !== "vector";

  return (
    <Card className="gap-0 pb-0 shadow-none">
      <CardHeader className="gap-3 pb-4 sm:grid-cols-[1fr_auto]">
        <div className="space-y-1.5">
          <CardTitle>
            {configLabel(configs, run.config_name)} · {formatDateTime(run.created_at)}
          </CardTitle>
          <CardDescription>
            {run.config.retrieval_mode}
            {expanded ? " + synonyms" : ""}, {run.config.chunk_size}-token chunks, top {run.config.top_k},{" "}
            {model}.
          </CardDescription>
        </div>
        <SegmentedControl
          label="Filter questions"
          value={filter}
          options={[
            { value: "all", label: `All ${run.results.length}` },
            { value: "passed", label: `Passed ${passed.length}` },
            { value: "failed", label: `Failed ${failed.length}` },
          ]}
          onChange={setFilter}
        />
      </CardHeader>
      <CardContent className="px-0">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-y bg-muted/40 px-6 py-2 text-xs text-muted-foreground">
          <span>Retrieved pages, best first:</span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-5 rounded-full bg-primary" /> expected page
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-5 rounded-full bg-muted ring-1 ring-border" /> same document
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3 w-5 rounded-full border border-dashed border-muted-foreground" /> other document
          </span>
        </div>
        {shown.length ? (
          <ul>
            {shown.map((result) => (
              <ResultRow key={result.question_id} result={result} />
            ))}
          </ul>
        ) : (
          <p className="px-6 py-10 text-center text-muted-foreground">
            {run.status === "running" ? "Results appear here as questions finish." : "No questions match this filter."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
