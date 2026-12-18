"use client";

import { ArrowUp, Square } from "lucide-react";
import { forwardRef, useImperativeHandle, useRef, useState, type KeyboardEvent } from "react";

import { ScopePicker, type Scope } from "@/components/chat/document-scope";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { DocumentInfo } from "@/lib/types";

const MAX_HEIGHT_PX = 200;

export interface ComposerHandle {
  focus: () => void;
  fill: (text: string) => void;
}

interface ComposerProps {
  busy: boolean;
  documents: DocumentInfo[];
  scope: Scope;
  onScopeChange: (scope: Scope) => void;
  onSend: (question: string) => void;
  onStop: () => void;
  status: string;
}

export const Composer = forwardRef<ComposerHandle, ComposerProps>(function Composer(
  { busy, documents, scope, onScopeChange, onSend, onStop, status },
  ref,
) {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const resize = () => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, MAX_HEIGHT_PX)}px`;
  };

  useImperativeHandle(ref, () => ({
    focus: () => textareaRef.current?.focus(),
    fill: (value: string) => {
      setText(value);
      requestAnimationFrame(resize);
      textareaRef.current?.focus();
    },
  }));

  const send = () => {
    const question = text.trim();
    if (!question || busy) return;
    onSend(question);
    setText("");
    requestAnimationFrame(resize);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-4">
      <div className="rounded-xl border bg-background shadow-xs transition-colors focus-within:border-ring/60">
        <Textarea
          ref={textareaRef}
          value={text}
          rows={1}
          onChange={(event) => {
            setText(event.target.value);
            resize();
          }}
          onKeyDown={onKeyDown}
          placeholder="Ask about your documents…"
          aria-label="Question"
          className="max-h-[200px] min-h-12 resize-none border-0 bg-transparent px-4 pt-3.5 shadow-none focus-visible:ring-0 dark:bg-transparent"
        />
        <div className="flex items-center justify-between gap-2 px-2 pb-2">
          <ScopePicker documents={documents} scope={scope} onChange={onScopeChange} />
          {busy ? (
            <Button size="icon" variant="secondary" onClick={onStop} aria-label="Stop answering">
              <Square className="fill-current" />
            </Button>
          ) : (
            <Button size="icon" onClick={send} disabled={!text.trim()} aria-label="Send question">
              <ArrowUp />
            </Button>
          )}
        </div>
      </div>
      <p className="mt-2 text-center text-xs text-muted-foreground">{status}</p>
    </div>
  );
});
