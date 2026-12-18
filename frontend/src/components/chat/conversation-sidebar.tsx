"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, MessageSquare, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ScopeList, type Scope } from "@/components/chat/document-scope";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { dayGroup } from "@/lib/format";
import { queryKeys, useConversations } from "@/lib/queries";
import type { ConversationSummary, DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

function groupByDay(conversations: ConversationSummary[]): Array<[string, ConversationSummary[]]> {
  const groups = new Map<string, ConversationSummary[]>();
  for (const conversation of conversations) {
    const label = dayGroup(conversation.updated_at);
    groups.set(label, [...(groups.get(label) ?? []), conversation]);
  }
  return [...groups.entries()];
}

interface ConversationListProps {
  activeId: string | null;
  onOpen: (id: string | null) => void;
}

function ConversationList({ activeId, onOpen }: ConversationListProps) {
  const queryClient = useQueryClient();
  const { data: conversations, isPending } = useConversations();
  const remove = useMutation({
    mutationFn: api.deleteConversation,
    onSuccess: (_, id) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.conversations });
      if (id === activeId) onOpen(null);
      toast.success("Conversation deleted");
    },
    onError: (error) => toast.error(error.message),
  });

  if (isPending) {
    return (
      <div className="space-y-2 px-2" aria-label="Loading conversations">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-7 w-full" />
        ))}
      </div>
    );
  }
  if (!conversations?.length) {
    return <p className="px-3 text-xs text-muted-foreground">Your chats will appear here.</p>;
  }
  return (
    <nav aria-label="Conversations" className="space-y-4">
      {groupByDay(conversations).map(([label, items]) => (
        <div key={label}>
          <p className="px-3 pb-1 text-xs font-medium text-muted-foreground">{label}</p>
          <ul className="space-y-0.5">
            {items.map((conversation) => (
              <li key={conversation.id} className="group relative">
                <button
                  type="button"
                  onClick={() => onOpen(conversation.id)}
                  aria-current={conversation.id === activeId ? "page" : undefined}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-md py-1.5 pr-8 pl-3 text-left outline-none hover:bg-accent focus-visible:ring-3 focus-visible:ring-ring/50",
                    conversation.id === activeId && "bg-accent font-medium",
                  )}
                >
                  <MessageSquare aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
                  <span className="truncate">{conversation.title}</span>
                </button>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label={`Delete "${conversation.title}"`}
                  onClick={() => remove.mutate(conversation.id)}
                  className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

interface ConversationSidebarProps extends ConversationListProps {
  documents: DocumentInfo[];
  documentsLoading: boolean;
  scope: Scope;
  onScopeChange: (scope: Scope) => void;
}

export function ConversationSidebar({
  activeId,
  onOpen,
  documents,
  documentsLoading,
  scope,
  onScopeChange,
}: ConversationSidebarProps) {
  const [documentsOpen, setDocumentsOpen] = useState(true);

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 py-3">
      <div className="px-3">
        <Button variant="outline" className="w-full justify-start" onClick={() => onOpen(null)}>
          <Plus aria-hidden />
          New chat
          <kbd className="ml-auto hidden rounded border xl:inline bg-muted px-1.5 font-mono text-[0.65rem] text-muted-foreground">
            Ctrl K
          </kbd>
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-1">
        <ConversationList activeId={activeId} onOpen={onOpen} />
      </div>
      <div className="border-t px-1 pt-2">
        <button
          type="button"
          onClick={() => setDocumentsOpen((open) => !open)}
          aria-expanded={documentsOpen}
          className="flex w-full items-center justify-between rounded-md px-2 py-1 text-xs font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          Documents in scope
          <ChevronDown aria-hidden className={cn("size-3.5 transition-transform", !documentsOpen && "-rotate-90")} />
        </button>
        {documentsOpen ? (
          <div className="mt-1 max-h-56 overflow-y-auto">
            {documentsLoading ? (
              <Skeleton className="mx-2 h-16" />
            ) : (
              <ScopeList documents={documents} scope={scope} onChange={onScopeChange} />
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
