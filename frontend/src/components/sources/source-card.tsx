import { FileText } from "lucide-react";
import type { ReactNode } from "react";

import { queryTerms } from "@/lib/format";
import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** The snippet with words from the query in bold. */
export function BoldTerms({ text, query }: { text: string; query: string }): ReactNode {
  const terms = queryTerms(query);
  if (terms.length === 0) return text;
  const pattern = new RegExp(`\\b(${terms.map(escapeRegExp).join("|")})\\w*`, "gi");
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const index = match.index ?? 0;
    parts.push(text.slice(last, index));
    parts.push(
      <strong key={index} className="font-semibold text-foreground">
        {match[0]}
      </strong>,
    );
    last = index + match[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

interface SourceCardProps {
  source: Source;
  query: string;
  active: boolean;
  onOpen: () => void;
}

export function SourceCard({ source, query, active, onOpen }: SourceCardProps) {
  const relevance = Math.round(Math.max(0, Math.min(1, source.score)) * 100);
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open source ${source.n}: ${source.document_name}, page ${source.page}`}
      className={cn(
        "w-full rounded-xl border p-3 text-left transition-colors outline-none hover:border-primary/40 hover:bg-accent/40 focus-visible:ring-3 focus-visible:ring-ring/50",
        active && "border-primary/50 bg-primary/5",
      )}
    >
      <div className="flex items-center gap-2">
        <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[0.7rem] font-semibold text-primary">
          {source.n}
        </span>
        <FileText aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
        <span className="truncate font-medium" title={source.document_name}>
          {source.document_name}
        </span>
        <span className="ml-auto shrink-0 text-xs text-muted-foreground">p. {source.page}</span>
      </div>
      <div className="mt-2 flex items-center gap-2" title={`Relevance ${relevance}%`}>
        <div className="h-1 flex-1 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-primary" style={{ width: `${relevance}%` }} />
        </div>
        <span className="w-8 text-right text-[0.7rem] text-muted-foreground tabular-nums">{relevance}%</span>
      </div>
      <p className="mt-2 line-clamp-4 text-[0.8rem] leading-relaxed text-muted-foreground">
        <BoldTerms text={source.snippet} query={query} />
      </p>
    </button>
  );
}
