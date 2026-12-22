"use client";

import { ArrowUpRight, Files, TriangleAlert, Upload } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { canUpload, useHealth } from "@/lib/queries";
import type { DocumentInfo } from "@/lib/types";

/** Starter questions for the bundled sample PDFs, shown only while that sample is ready. */
const SUGGESTIONS: Array<{ file: string; label: string; question: string }> = [
  {
    file: "nist_sp800_63b_4_authentication.pdf",
    label: "SP 800-63B",
    question: "What are the minimum password length requirements?",
  },
  {
    file: "nist_csf_2_0.pdf",
    label: "Cybersecurity Framework 2.0",
    question: "What are the six functions of the Cybersecurity Framework?",
  },
  {
    file: "nist_ai_rmf_1_0.pdf",
    label: "AI RMF 1.0",
    question: "What characteristics make an AI system trustworthy?",
  },
  {
    file: "nist_sp800_61r3_incident_response.pdf",
    label: "SP 800-61r3",
    question: "How should an organization prepare for incident response?",
  },
  {
    file: "nist_ai_600_1_genai_profile.pdf",
    label: "Generative AI Profile",
    question: "Which risks are unique to or worsened by generative AI?",
  },
  {
    file: "nist_sp800_218_ssdf.pdf",
    label: "SSDF",
    question: "What practices does the SSDF recommend to protect software?",
  },
];
const MAX_SUGGESTIONS = 4;

function LlmNotice() {
  const { data: health } = useHealth();
  if (!health || health.llm === "ok") return null;
  const message =
    health.llm === "not_configured"
      ? "No language model is configured. Set LLM_MODEL and LLM_API_KEY in .env, then restart the backend."
      : "The language model is not reachable right now. Answers will fail until it is back.";
  return (
    <div className="flex gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-3 text-left text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
      <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
      <p>{message}</p>
    </div>
  );
}

interface EmptyStateProps {
  documents: DocumentInfo[];
  /** While true, placeholder cards hold the suggestions' place, so nothing below them jumps. */
  loading: boolean;
  onAsk: (question: string) => void;
}

function SuggestionSkeletons() {
  return (
    <ul aria-hidden className="grid w-full gap-2 sm:grid-cols-2">
      {Array.from({ length: MAX_SUGGESTIONS }, (_, i) => (
        <li key={i}>
          <Skeleton className="h-[76px] rounded-xl" />
        </li>
      ))}
    </ul>
  );
}

export function EmptyState({ documents, loading, onAsk }: EmptyStateProps) {
  const { data: health } = useHealth();
  const ready = new Set(documents.filter((d) => d.status === "ready").map((d) => d.name));
  const suggestions = SUGGESTIONS.filter((s) => ready.has(s.file)).slice(0, MAX_SUGGESTIONS);

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col items-center gap-6 px-4 py-12 text-center">
      <div className="flex size-12 items-center justify-center rounded-xl bg-primary/10 text-2xl text-primary">
        ◆
      </div>
      <div className="space-y-1.5">
        <h1 className="text-2xl font-semibold tracking-tight">Ask your documents</h1>
        <p className="text-muted-foreground">
          Answers come only from your PDFs, with a citation to the exact page for every claim.
        </p>
      </div>
      <LlmNotice />
      {loading ? <SuggestionSkeletons /> : null}
      {!loading && suggestions.length > 0 ? (
        <ul className="grid w-full gap-2 sm:grid-cols-2">
          {suggestions.map((suggestion) => (
            <li key={suggestion.question}>
              <button
                type="button"
                onClick={() => onAsk(suggestion.question)}
                className="group flex h-full w-full flex-col gap-1 rounded-xl border p-3.5 text-left transition-colors outline-none hover:border-primary/40 hover:bg-accent/50 focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                <span className="flex items-start justify-between gap-2 font-medium">
                  {suggestion.question}
                  <ArrowUpRight
                    aria-hidden
                    className="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
                  />
                </span>
                <span className="text-xs text-muted-foreground">{suggestion.label}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <Button variant="outline" asChild>
        <Link href="/documents">
          {canUpload(health) ? <Upload aria-hidden /> : <Files aria-hidden />}
          {canUpload(health) ? "Upload your own PDF" : "See the sample documents"}
        </Link>
      </Button>
    </div>
  );
}
