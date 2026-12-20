"use client";

import type { ComponentProps } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Source } from "@/lib/types";

/** [n], or the native gpt-oss marker such as 【4†L13-L16】 that the server rewrites when done. */
const CITATION_RE = /\[(\d{1,3})\](?!\()|【(\d{1,3})(?:†[^】]*)?】/g;
const CITE_PREFIX = "#cite-";

/** Turn citation markers into links the renderer below shows as citation chips. */
function linkCitations(text: string): string {
  return text.replace(
    CITATION_RE,
    (_, plain: string | undefined, native: string | undefined) => {
      const n = plain ?? native;
      return `[${n}](${CITE_PREFIX}${n})`;
    },
  );
}

interface CitationChipProps {
  source: Source;
  onCite: (n: number) => void;
}

function CitationChip({ source, onCite }: CitationChipProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={() => onCite(source.n)}
          aria-label={`Source ${source.n}: ${source.document_name}, page ${source.page}`}
          className="ml-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] -translate-y-px items-center justify-center rounded-full bg-primary/10 px-1.5 align-middle text-[0.7rem] font-semibold text-primary transition-colors outline-none hover:bg-primary hover:text-primary-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {source.n}
        </button>
      </TooltipTrigger>
      <TooltipContent>
        {source.document_name} · page {source.page}
      </TooltipContent>
    </Tooltip>
  );
}

interface MarkdownAnswerProps {
  text: string;
  sources: Source[];
  onCite: (n: number) => void;
}

export function MarkdownAnswer({ text, sources, onCite }: MarkdownAnswerProps) {
  const byNumber = new Map(sources.map((source) => [source.n, source]));
  const components: Components = {
    a: ({ href, children, ...props }: ComponentProps<"a">) => {
      if (href?.startsWith(CITE_PREFIX)) {
        const source = byNumber.get(Number(href.slice(CITE_PREFIX.length)));
        return source ? <CitationChip source={source} onCite={onCite} /> : null;
      }
      return (
        <a href={href} target="_blank" rel="noreferrer" {...props}>
          {children}
        </a>
      );
    },
  };

  return (
    <div className="answer-markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {linkCitations(text)}
      </ReactMarkdown>
    </div>
  );
}
