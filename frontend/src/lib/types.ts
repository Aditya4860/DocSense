export type DependencyState = "ok" | "unreachable" | "not_configured";

export interface Health {
  status: "ok";
  qdrant: DependencyState;
  llm: DependencyState;
  demo_mode: boolean;
  max_upload_mb: number;
  /** 0: no page limit. */
  max_upload_pages: number;
  /** Demo mode: uploads one browser may keep (0: uploads off), and minutes until they are deleted. */
  visitor_max_documents: number;
  visitor_ttl_minutes: number;
}

export type DocumentStatus = "queued" | "processing" | "ready" | "failed";

export interface DocumentInfo {
  id: string;
  name: string;
  status: DocumentStatus;
  error: string | null;
  page_count: number;
  chunk_count: number;
  /** Share of the ingestion done, 0 to 1, while processing. */
  progress: number;
  size_bytes: number;
  is_sample: boolean;
  created_at: string;
  /** Demo mode: when this browser's own upload is deleted; null for shared documents. */
  expires_at: string | null;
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

export interface EvalConfigInfo {
  name: string;
  label: string;
  description: string;
  retrieval_mode: string;
  chunk_size: number;
  top_k: number;
  /** The config this one adds question restatement to, if any. */
  restates: string | null;
}

export type EvalRunStatus = "running" | "done" | "failed";

export type EvalMetricKey =
  | "hit_rate"
  | "hit_rate_everyday"
  | "mrr"
  | "refusal_accuracy"
  | "faithfulness"
  | "correctness"
  | "latency_p50_ms"
  | "latency_p95_ms"
  | "cost_per_question";

export type EvalMetrics = Partial<Record<EvalMetricKey, number | null>>;

export interface EvalRunConfig {
  label?: string;
  retrieval_mode: string;
  chunk_size: number;
  top_k: number;
  /** Queries expanded with the synonym list; absent in runs from before it existed. */
  synonyms?: boolean;
  llm: string | null;
  judge: string | null;
}

export interface EvalRunSummary {
  id: string;
  config_name: string;
  config: EvalRunConfig;
  status: EvalRunStatus;
  error: string | null;
  question_count: number;
  completed_count: number;
  metrics: EvalMetrics;
  created_at: string;
  finished_at: string | null;
}

export interface RetrievedPage {
  document: string;
  page: number;
  score: number;
}

export interface EvalQuestionResult {
  question_id: string;
  question: string;
  answerable: boolean;
  wording: "document" | "everyday";
  expected_document: string | null;
  expected_page: number | null;
  retrieved: RetrievedPage[];
  hit: boolean | null;
  reciprocal_rank: number | null;
  refused: boolean | null;
  answer: string | null;
  correctness: number | null;
  faithfulness: number | null;
  judge_note: string | null;
  latency_ms: number;
  cost: number | null;
  passed: boolean | null;
}

export interface EvalRunDetail extends EvalRunSummary {
  results: EvalQuestionResult[];
}

export interface StartEvalRun {
  config: string;
  retrieval_only: boolean;
  limit?: number;
}
