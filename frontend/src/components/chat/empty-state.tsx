"use client";

import { ArrowUpRight, FileText, Files, TriangleAlert, Upload } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { plural } from "@/lib/format";
import { canUpload, useHealth } from "@/lib/queries";
import type { DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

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
/** Sample questions kept beside the visitor's own documents. */
const SUGGESTIONS_BESIDE_OWN = 2;

const CARD =
  "group flex h-full w-full flex-col gap-1 rounded-xl border p-3.5 text-left transition-colors outline-none hover:border-primary/40 hover:bg-accent/50 focus-visible:ring-3 focus-visible:ring-ring/50";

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
  /** Narrows the search to one document. */
  onAskAbout: (documentId: string) => void;
  /** The document the search is narrowed to, if it is just one. */
  activeId: string | null;
}

function SectionTitle({ children }: { children: string }) {
  return <h2 className="text-left text-xs font-medium text-muted-foreground">{children}</h2>;
}

type OwnDocumentsProps = Pick<EmptyStateProps, "documents" | "onAskAbout" | "activeId">;

/** The documents the user uploaded: a card narrows the search to one of them. */
function OwnDocuments({ documents, onAskAbout, activeId }: OwnDocumentsProps) {
  return (
    <ul className="grid w-full gap-2 sm:grid-cols-2">
      {documents.map((document) => (
        <li key={document.id}>
          <button
            type="button"
            onClick={() => onAskAbout(document.id)}
            aria-pressed={document.id === activeId}
            className={cn(CARD, "aria-pressed:border-primary/60 aria-pressed:bg-primary/5")}
          >
            <span className="flex w-full items-start justify-between gap-2 font-medium">
              <span className="flex min-w-0 items-center gap-2">
                <FileText aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                <span className="truncate" title={document.name}>
                  {document.name}
                </span>
              </span>
              <ArrowUpRight
                aria-hidden
                className="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
              />
            </span>
            <span className="text-xs text-muted-foreground">
              Ask about this PDF only · {plural(document.page_count, "page")}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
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

export function EmptyState({ documents, loading, onAsk, onAskAbout, activeId }: EmptyStateProps) {
  const { data: health } = useHealth();
  const readyDocuments = documents.filter((d) => d.status === "ready");
  const own = readyDocuments.filter((d) => !d.is_sample).slice(0, MAX_SUGGESTIONS);
  const ready = new Set(readyDocuments.map((d) => d.name));
  const suggestions = SUGGESTIONS.filter((s) => ready.has(s.file)).slice(
    0,
    own.length > 0 ? SUGGESTIONS_BESIDE_OWN : MAX_SUGGESTIONS,
  );
  const titled = own.length > 0 && suggestions.length > 0;
  const uploadLabel = own.length > 0 ? "Upload another PDF" : "Upload your own PDF";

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
      {!loading && own.length > 0 ? (
        <section className="w-full space-y-2">
          <SectionTitle>Your documents</SectionTitle>
          <OwnDocuments documents={own} onAskAbout={onAskAbout} activeId={activeId} />
        </section>
      ) : null}
      {!loading && suggestions.length > 0 ? (
        <section className="w-full space-y-2">
          {titled ? <SectionTitle>Or try a sample question</SectionTitle> : null}
          <ul className="grid w-full gap-2 sm:grid-cols-2">
            {suggestions.map((suggestion) => (
              <li key={suggestion.question}>
                <button type="button" onClick={() => onAsk(suggestion.question)} className={CARD}>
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
        </section>
      ) : null}
      <Button variant="outline" asChild>
        <Link href="/documents">
          {canUpload(health) ? <Upload aria-hidden /> : <Files aria-hidden />}
          {canUpload(health) ? uploadLabel : "See the sample documents"}
        </Link>
      </Button>
    </div>
  );
}
