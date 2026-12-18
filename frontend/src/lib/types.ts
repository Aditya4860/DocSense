export type DependencyState = "ok" | "unreachable" | "not_configured";

export interface Health {
  status: "ok";
  qdrant: DependencyState;
  llm: DependencyState;
  demo_mode: boolean;
  max_upload_mb: number;
}

export type DocumentStatus = "queued" | "processing" | "ready" | "failed";

export interface DocumentInfo {
  id: string;
  name: string;
  status: DocumentStatus;
  error: string | null;
  page_count: number;
  chunk_count: number;
  size_bytes: number;
  is_sample: boolean;
  created_at: string;
}

export interface Source {
  n: number;
  document_id: string;
  document_name: string;
  page: number;
  snippet: string;
  score: number;
}

export type PipelineStep = "rewriting" | "searching" | "reranking" | "writing";

export interface AnswerDone {
  answer: string;
  cited: number[];
  not_covered: boolean;
  query: string;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost: number;
  currency: string;
  message_id: string;
  conversation_id: string;
}

export interface ChatRequest {
  question: string;
  conversation_id?: string;
  document_ids?: string[];
}

export type ChatEvent =
  | { event: "status"; data: { step: PipelineStep; query?: string } }
  | { event: "sources"; data: { sources: Source[] } }
  | { event: "token"; data: { text: string } }
  | { event: "done"; data: AnswerDone }
  | { event: "error"; data: { message: string; conversation_id?: string } };

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  not_covered: boolean;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost: number | null;
  feedback: number | null;
}

export interface Conversation extends ConversationSummary {
  messages: StoredMessage[];
}

export type Rating = "up" | "down";
