"use client";

import { ArrowLeft, FileSearch, PanelRightClose, PanelRightOpen } from "lucide-react";
import dynamic from "next/dynamic";

import type { UiMessage } from "@/components/chat/use-chat";
import { SourceCard } from "@/components/sources/source-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

const PdfViewer = dynamic(
  () => import("@/components/sources/pdf-viewer").then((module) => module.PdfViewer),
  { ssr: false, loading: () => <Skeleton className="m-3 aspect-[1/1.3] rounded-md" /> },
);

interface SourcesPaneProps {
  message: UiMessage | undefined;
  openSource: number | null;
  onOpenSource: (n: number | null) => void;
  collapsed: boolean;
  onToggleCollapsed?: () => void;
}

function EmptySources({ message }: { message: UiMessage | undefined }) {
  if (message?.state === "streaming") {
    return (
      <div className="space-y-2 p-3" aria-label="Finding sources">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-28 w-full rounded-xl" />
        ))}
      </div>
    );
  }
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-muted-foreground">
      <FileSearch aria-hidden className="size-8 opacity-50" />
      <p>{message ? "No sources were used for this answer." : "Sources for an answer appear here."}</p>
    </div>
  );
}

export function SourcesPane({
  message,
  openSource,
  onOpenSource,
  collapsed,
  onToggleCollapsed,
}: SourcesPaneProps) {
  const sources = message?.sources ?? [];
  const open = sources.find((source) => source.n === openSource);

  if (collapsed) {
    return (
      <div className="flex justify-center py-3">
        <Button variant="ghost" size="icon" aria-label="Show sources" onClick={onToggleCollapsed}>
          <PanelRightOpen />
        </Button>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        {open ? (
          <>
            <Button variant="ghost" size="icon-sm" aria-label="Back to all sources" onClick={() => onOpenSource(null)}>
              <ArrowLeft />
            </Button>
            <p className="min-w-0 truncate font-medium" title={open.document_name}>
              <span className="text-primary">[{open.n}]</span> {open.document_name}
            </p>
          </>
        ) : (
          <p className="font-medium">
            Sources
            {sources.length > 0 ? <span className="ml-1.5 text-muted-foreground">{sources.length}</span> : null}
          </p>
        )}
        {onToggleCollapsed ? (
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Hide sources"
            onClick={onToggleCollapsed}
            className="ml-auto text-muted-foreground"
          >
            <PanelRightClose />
          </Button>
        ) : null}
      </div>
      {open ? (
        <PdfViewer
          key={`${open.document_id}:${open.page}:${open.n}`}
          fileUrl={api.documentFileUrl(open.document_id)}
          page={open.page}
          snippet={open.snippet}
        />
      ) : sources.length > 0 ? (
        <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
          {sources.map((source) => (
            <li key={source.n}>
              <SourceCard
                source={source}
                query={message?.query ?? ""}
                active={source.n === openSource}
                onOpen={() => onOpenSource(source.n)}
              />
            </li>
          ))}
        </ul>
      ) : (
        <EmptySources message={message} />
      )}
    </div>
  );
}
