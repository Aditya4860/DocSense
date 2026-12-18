"use client";

import { CircleAlert, Copy, Info, ThumbsDown, ThumbsUp } from "lucide-react";
import dynamic from "next/dynamic";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { StepIndicator } from "@/components/chat/step-indicator";
import type { UiMessage } from "@/components/chat/use-chat";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatCost, formatDuration, formatTokens, plural } from "@/lib/format";
import type { Rating } from "@/lib/types";
import { cn } from "@/lib/utils";

// The Markdown renderer is the chat page's largest dependency: load it with the first answer,
// not with the page.
const MarkdownAnswer = dynamic(
  () => import("@/components/chat/markdown-answer").then((module) => module.MarkdownAnswer),
  { loading: () => <Skeleton className="h-5 w-3/4" /> },
);

function metaLine(message: UiMessage): string {
  const parts = [plural(message.sources.length, "source")];
  if (message.latencyMs !== null) parts.push(formatDuration(message.latencyMs));
  if (message.tokens) parts.push(formatTokens(message.tokens));
  if (message.cost) parts.push(formatCost(message.cost, message.currency));
  return parts.join(" · ");
}

interface IconActionProps {
  label: string;
  pressed?: boolean;
  onClick: () => void;
  children: ReactNode;
}

function IconAction({ label, pressed, onClick, children }: IconActionProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={label}
          aria-pressed={pressed}
          onClick={onClick}
          className={cn("text-muted-foreground", pressed && "text-primary")}
        >
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function NotCovered({ text }: { text: string }) {
  return (
    <div className="flex gap-2.5 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-3 text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
      <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div>
        <p className="font-medium">{text}</p>
        <p className="mt-0.5 text-xs opacity-80">
          Try rephrasing the question, or include more documents in the search.
        </p>
      </div>
    </div>
  );
}

interface AssistantMessageProps {
  message: UiMessage;
  onCite: (n: number) => void;
  onRate: (rating: Rating | null) => void;
}

function AssistantFooter({ message, onRate }: Omit<AssistantMessageProps, "onCite">) {
  const copy = async () => {
    await navigator.clipboard.writeText(message.content);
    toast.success("Answer copied");
  };
  const toggle = (rating: Rating) => onRate(message.feedback === rating ? null : rating);
  return (
    <div className="mt-2 flex items-center gap-0.5">
      <IconAction label="Copy answer" onClick={() => void copy()}>
        <Copy />
      </IconAction>
      {message.serverId ? (
        <>
          <IconAction label="Good answer" pressed={message.feedback === "up"} onClick={() => toggle("up")}>
            <ThumbsUp />
          </IconAction>
          <IconAction
            label="Bad answer"
            pressed={message.feedback === "down"}
            onClick={() => toggle("down")}
          >
            <ThumbsDown />
          </IconAction>
        </>
      ) : null}
      <span className="ml-2 text-xs text-muted-foreground">{metaLine(message)}</span>
    </div>
  );
}

function AssistantMessage({ message, onCite, onRate }: AssistantMessageProps) {
  const streaming = message.state === "streaming";
  return (
    <div className="flex gap-3">
      <span aria-hidden className="mt-0.5 text-primary">
        ◆
      </span>
      <div className="min-w-0 flex-1">
        {streaming ? <StepIndicator steps={message.steps} /> : null}
        {message.notCovered ? (
          <NotCovered text={message.content} />
        ) : message.content ? (
          <div className={cn(streaming && "mt-2")}>
            <MarkdownAnswer text={message.content} sources={message.sources} onCite={onCite} />
          </div>
        ) : null}
        {message.state === "error" ? (
          <div className="mt-2 flex gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3.5 py-3 text-destructive">
            <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
            <p>{message.error ?? "Something went wrong while answering."}</p>
          </div>
        ) : null}
        {message.state === "done" && message.content ? (
          <AssistantFooter message={message} onRate={onRate} />
        ) : null}
      </div>
    </div>
  );
}

interface MessageItemProps {
  message: UiMessage;
  onCite: (message: UiMessage, n: number) => void;
  onRate: (message: UiMessage, rating: Rating | null) => void;
}

export function MessageItem({ message, onCite, onRate }: MessageItemProps) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl bg-muted px-4 py-2.5 whitespace-pre-wrap">
          {message.content}
        </p>
      </div>
    );
  }
  return (
    <AssistantMessage
      message={message}
      onCite={(n) => onCite(message, n)}
      onRate={(rating) => onRate(message, rating)}
    />
  );
}
