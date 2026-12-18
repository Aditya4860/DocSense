"use client";

import { useEffect, useRef } from "react";

import { MessageItem } from "@/components/chat/message-item";
import type { UiMessage } from "@/components/chat/use-chat";
import { Skeleton } from "@/components/ui/skeleton";
import type { Rating } from "@/lib/types";

const STICKY_PX = 160;

interface MessageListProps {
  messages: UiMessage[];
  loading: boolean;
  onCite: (message: UiMessage, n: number) => void;
  onRate: (message: UiMessage, rating: Rating | null) => void;
}

export function MessageList({ messages, loading, onCite, onRate }: MessageListProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lastCount = useRef(0);

  // Follow the streaming answer while the reader is near the bottom; jump down on new messages.
  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < STICKY_PX;
    if (messages.length !== lastCount.current || nearBottom) {
      element.scrollTop = element.scrollHeight;
    }
    lastCount.current = messages.length;
  }, [messages]);

  return (
    <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 py-6">
        {loading ? (
          <div className="space-y-6" aria-label="Loading conversation">
            <Skeleton className="ml-auto h-10 w-2/3 rounded-2xl" />
            <div className="space-y-2">
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          </div>
        ) : (
          messages.map((message) => (
            <MessageItem key={message.id} message={message} onCite={onCite} onRate={onRate} />
          ))
        )}
      </div>
    </div>
  );
}
