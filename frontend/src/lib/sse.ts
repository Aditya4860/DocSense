import { API_URL, ApiError, errorMessage } from "@/lib/api";
import type { ChatEvent, ChatRequest } from "@/lib/types";
import { withVisitor } from "@/lib/visitor";

const EVENT_NAMES = new Set<ChatEvent["event"]>(["status", "sources", "token", "done", "error"]);

/** Parse one SSE block ("event: x\ndata: {...}") into a typed chat event. */
export function parseEvent(block: string): ChatEvent | null {
  let name = "";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  if (!EVENT_NAMES.has(name as ChatEvent["event"]) || data.length === 0) return null;
  return { event: name, data: JSON.parse(data.join("\n")) } as ChatEvent;
}

/** POST /chat and yield its server-sent events as they arrive. */
export async function* streamChat(body: ChatRequest, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  const response = await fetch(`${API_URL}/chat`, {
    method: "POST",
    headers: withVisitor({ "Content-Type": "application/json", Accept: "text/event-stream" }),
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replaceAll("\r\n", "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const event = parseEvent(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + 2);
      if (event) yield event;
      boundary = buffer.indexOf("\n\n");
    }
  }
}
