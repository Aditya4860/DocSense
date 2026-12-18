"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { api } from "@/lib/api";
import { queryKeys } from "@/lib/queries";
import { streamChat } from "@/lib/sse";
import type { ChatEvent, PipelineStep, Rating, Source, StoredMessage } from "@/lib/types";

export interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  steps: PipelineStep[];
  state: "streaming" | "done" | "error";
  error: string | null;
  notCovered: boolean;
  latencyMs: number | null;
  tokens: number | null;
  cost: number | null;
  currency: string;
  feedback: Rating | null;
  /** The search query (after rewriting), used to bold matching words in snippets. */
  query: string;
  serverId: string | null;
}

interface Thread {
  key: string | null;
  messages: UiMessage[];
}

let localIds = 0;
const nextId = () => `local-${++localIds}`;

function message(role: UiMessage["role"], content: string, query: string): UiMessage {
  return {
    id: nextId(),
    role,
    content,
    sources: [],
    steps: [],
    state: role === "user" ? "done" : "streaming",
    error: null,
    notCovered: false,
    latencyMs: null,
    tokens: null,
    cost: null,
    currency: "USD",
    feedback: null,
    query,
    serverId: null,
  };
}

function toRating(feedback: number | null): Rating | null {
  if (feedback === 1) return "up";
  if (feedback === -1) return "down";
  return null;
}

function fromStored(stored: StoredMessage[]): UiMessage[] {
  let question = "";
  return stored.map((m) => {
    if (m.role === "user") question = m.content;
    const tokens =
      m.input_tokens === null && m.output_tokens === null
        ? null
        : (m.input_tokens ?? 0) + (m.output_tokens ?? 0);
    return {
      ...message(m.role, m.content, question),
      id: m.id,
      serverId: m.id,
      state: "done",
      sources: m.sources,
      notCovered: m.not_covered,
      latencyMs: m.latency_ms,
      tokens,
      cost: m.cost,
      feedback: toRating(m.feedback),
    };
  });
}

function applyEvent(m: UiMessage, event: ChatEvent): UiMessage {
  switch (event.event) {
    case "status":
      return { ...m, steps: [...m.steps, event.data.step], query: event.data.query ?? m.query };
    case "sources":
      return { ...m, sources: event.data.sources };
    case "token":
      return { ...m, content: m.content + event.data.text };
    case "done": {
      const d = event.data;
      return {
        ...m,
        content: d.answer,
        state: "done",
        notCovered: d.not_covered,
        latencyMs: d.latency_ms,
        tokens: d.input_tokens + d.output_tokens,
        cost: d.cost,
        currency: d.currency,
        query: d.query,
        serverId: d.message_id,
      };
    }
    case "error":
      return { ...m, state: "error", error: event.data.message };
  }
}

function conversationOf(event: ChatEvent): string | undefined {
  if (event.event === "done") return event.data.conversation_id;
  if (event.event === "error") return event.data.conversation_id;
  return undefined;
}

/**
 * Messages of the open conversation, plus `ask` to stream a new answer into it.
 * `conversationId` comes from the URL; `onCreated` is called when the server assigns an id to
 * a new conversation, so the URL can follow without reloading the thread.
 */
export function useChat(conversationId: string | null, onCreated: (id: string) => void) {
  const queryClient = useQueryClient();
  const [thread, setThread] = useState<Thread>({ key: null, messages: [] });
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const keyRef = useRef<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    controllerRef.current?.abort();
    keyRef.current = null;
    setThread({ key: null, messages: [] });
  }, []);

  useEffect(() => {
    if (conversationId === keyRef.current) return;
    controllerRef.current?.abort();
    if (!conversationId) {
      reset();
      return;
    }
    keyRef.current = conversationId;
    let cancelled = false;
    setLoading(true);
    setThread({ key: conversationId, messages: [] });
    queryClient
      .fetchQuery({
        queryKey: queryKeys.conversation(conversationId),
        queryFn: () => api.conversation(conversationId),
        staleTime: 0,
      })
      .then((conversation) => {
        if (!cancelled) setThread({ key: conversationId, messages: fromStored(conversation.messages) });
      })
      .catch((error: unknown) => {
        if (!cancelled) toast.error(error instanceof Error ? error.message : "Could not load chat");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId, queryClient, reset]);

  const ask = useCallback(
    async (question: string, documentIds: string[] | null) => {
      const user = message("user", question, question);
      const answer = message("assistant", "", question);
      const patch = (update: (m: UiMessage) => UiMessage) =>
        setThread((t) => ({ ...t, messages: t.messages.map((m) => (m.id === answer.id ? update(m) : m)) }));
      setThread((t) => ({ ...t, messages: [...t.messages, user, answer] }));
      const controller = new AbortController();
      controllerRef.current = controller;
      setBusy(true);
      const body = {
        question,
        conversation_id: keyRef.current ?? undefined,
        document_ids: documentIds ?? undefined,
      };
      try {
        for await (const event of streamChat(body, controller.signal)) {
          patch((m) => applyEvent(m, event));
          const created = conversationOf(event);
          if (created && created !== keyRef.current) {
            keyRef.current = created;
            setThread((t) => ({ ...t, key: created }));
            onCreated(created);
          }
          if (event.event === "error") toast.error(event.data.message);
        }
      } catch (error) {
        if (controller.signal.aborted) {
          patch((m) => ({ ...m, state: "done" }));
        } else {
          const text = error instanceof Error ? error.message : "Could not reach the server.";
          patch((m) => ({ ...m, state: "error", error: text }));
          toast.error(text);
        }
      } finally {
        setBusy(false);
        void queryClient.invalidateQueries({ queryKey: queryKeys.conversations });
      }
    },
    [onCreated, queryClient],
  );

  const stop = useCallback(() => controllerRef.current?.abort(), []);

  const rate = useCallback(async (target: UiMessage, rating: Rating | null) => {
    if (!target.serverId) return;
    const setFeedback = (feedback: Rating | null) =>
      setThread((t) => ({
        ...t,
        messages: t.messages.map((m) => (m.id === target.id ? { ...m, feedback } : m)),
      }));
    setFeedback(rating);
    try {
      await api.feedback(target.serverId, rating);
    } catch {
      setFeedback(target.feedback);
      toast.error("Could not save your feedback");
    }
  }, []);

  return { messages: thread.messages, loading, busy, ask, stop, rate, reset };
}
