"use client";

import { PanelLeft } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Composer, type ComposerHandle } from "@/components/chat/composer";
import { ConversationSidebar } from "@/components/chat/conversation-sidebar";
import { type Scope } from "@/components/chat/document-scope";
import { EmptyState } from "@/components/chat/empty-state";
import { MessageList } from "@/components/chat/message-list";
import { useChat, type UiMessage } from "@/components/chat/use-chat";
import { SourcesPane } from "@/components/sources/sources-pane";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { formatCost, formatDuration, plural } from "@/lib/format";
import { useDocuments } from "@/lib/queries";
import { cn } from "@/lib/utils";

type MobileTab = "chat" | "sources";

interface Selection {
  messageId: string;
  n: number | null;
}

function statusLine(scope: Scope, readyCount: number, last: UiMessage | undefined): string {
  const searching =
    scope === null
      ? `Searching all ${plural(readyCount, "document")}`
      : `Searching ${scope.length} of ${plural(readyCount, "document")}`;
  const parts = [searching];
  if (last?.latencyMs) parts.push(`~${formatDuration(last.latencyMs)}`);
  if (last?.cost) parts.push(formatCost(last.cost, last.currency));
  return parts.join(" · ");
}

export function ChatPage() {
  const router = useRouter();
  const conversationId = useSearchParams().get("c");
  const composerRef = useRef<ComposerHandle>(null);
  const [scope, setScope] = useState<Scope>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [tab, setTab] = useState<MobileTab>("chat");
  const [sourcesCollapsed, setSourcesCollapsed] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);

  const onCreated = useCallback(
    (id: string) => router.replace(`/?c=${id}`, { scroll: false }),
    [router],
  );
  const chat = useChat(conversationId, onCreated);
  const { reset } = chat;
  const { data: allDocuments = [], isPending: documentsLoading } = useDocuments();
  const readyDocuments = useMemo(() => allDocuments.filter((d) => d.status === "ready"), [allDocuments]);

  const answers = chat.messages.filter((m) => m.role === "assistant");
  const lastAnswer = answers.at(-1);
  const shownMessage = answers.find((m) => m.id === selection?.messageId) ?? lastAnswer;
  const openSource = shownMessage && shownMessage.id === selection?.messageId ? selection.n : null;

  const openConversation = useCallback(
    (id: string | null) => {
      setSheetOpen(false);
      setSelection(null);
      setTab("chat");
      if (id === null) reset();
      router.push(id ? `/?c=${id}` : "/", { scroll: false });
      composerRef.current?.focus();
    },
    [reset, router],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openConversation(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [openConversation]);

  const ask = (question: string) => {
    setSelection(null);
    const documentIds = scope?.filter((id) => readyDocuments.some((d) => d.id === id)) ?? null;
    void chat.ask(question, documentIds && documentIds.length > 0 ? documentIds : null);
  };

  const showTab = (value: MobileTab) => {
    setTab(value);
    if (value === "sources") setSourcesCollapsed(false);
  };

  // On desktop the pane collapses to a rail; on the mobile tabs layout it returns to the chat.
  const toggleSources = () => {
    if (window.matchMedia("(min-width: 1280px)").matches) setSourcesCollapsed((value) => !value);
    else setTab("chat");
  };

  const cite = (message: UiMessage, n: number) => {
    setSelection({ messageId: message.id, n });
    setSourcesCollapsed(false);
    setTab("sources");
  };

  const sidebar = (
    <ConversationSidebar
      activeId={conversationId}
      onOpen={openConversation}
      documents={readyDocuments}
      documentsLoading={documentsLoading}
      scope={scope}
      onScopeChange={setScope}
    />
  );

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b px-3 py-2 xl:hidden">
        <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Show conversations">
              <PanelLeft />
            </Button>
          </SheetTrigger>
          <SheetContent side="left" className="w-[280px] p-0">
            <SheetTitle className="sr-only">Conversations</SheetTitle>
            <div className="h-full pt-9">{sidebar}</div>
          </SheetContent>
        </Sheet>
        <Tabs value={tab} onValueChange={(value) => showTab(value as MobileTab)} className="ml-auto">
          <TabsList>
            <TabsTrigger value="chat">Chat</TabsTrigger>
            <TabsTrigger value="sources">
              Sources{shownMessage?.sources.length ? ` (${shownMessage.sources.length})` : ""}
            </TabsTrigger>
          </TabsList>
        </Tabs>
      </div>
      <div className="flex min-h-0 flex-1">
        <aside aria-label="Chat history" className="hidden w-[260px] shrink-0 border-r bg-sidebar xl:block">
          {sidebar}
        </aside>
        <section
          aria-label="Chat"
          className={cn("min-w-0 flex-1 flex-col", tab === "sources" ? "hidden xl:flex" : "flex")}
        >
          {chat.messages.length === 0 && !chat.loading ? (
            <div className="min-h-0 flex-1 overflow-y-auto">
              <EmptyState documents={allDocuments} onAsk={ask} />
            </div>
          ) : (
            <MessageList
              messages={chat.messages}
              loading={chat.loading}
              onCite={cite}
              onRate={(message, rating) => void chat.rate(message, rating)}
            />
          )}
          <Composer
            ref={composerRef}
            busy={chat.busy}
            documents={readyDocuments}
            scope={scope}
            onScopeChange={setScope}
            onSend={ask}
            onStop={chat.stop}
            status={statusLine(scope, readyDocuments.length, lastAnswer)}
          />
        </section>
        <aside
          aria-label="Sources"
          className={cn(
            "min-h-0 min-w-0 flex-col xl:flex xl:flex-none xl:border-l",
            tab === "sources" ? "flex flex-1" : "hidden",
            sourcesCollapsed ? "xl:w-14" : "xl:w-[420px]",
          )}
        >
          <SourcesPane
            message={shownMessage}
            openSource={openSource}
            onOpenSource={(n) => shownMessage && setSelection({ messageId: shownMessage.id, n })}
            collapsed={sourcesCollapsed}
            onToggleCollapsed={toggleSources}
          />
        </aside>
      </div>
    </div>
  );
}
