import type {
  Conversation,
  ConversationSummary,
  DocumentInfo,
  EvalConfigInfo,
  EvalRunDetail,
  EvalRunSummary,
  Health,
  Rating,
  StartEvalRun,
} from "@/lib/types";
import { setVisitorHeader, withVisitor } from "@/lib/visitor";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000")
  .trim()
  .replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function detailOf(body: unknown): string | null {
  if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
    return body.detail;
  }
  return null;
}

export async function errorMessage(response: Response): Promise<string> {
  try {
    const detail = detailOf(await response.json());
    if (detail) return detail;
  } catch {
    // Body was not JSON; fall back to the status text below.
  }
  return response.statusText || `Request failed with status ${response.status}`;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = withVisitor(init?.headers);
  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function postJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** Upload one PDF with progress reporting (fetch cannot report upload progress). */
function uploadDocument(file: File, onProgress: (fraction: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("files", file);
    xhr.open("POST", `${API_URL}/documents`);
    setVisitorHeader(xhr);
    xhr.responseType = "json";
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(1);
        resolve();
      } else {
        reject(new ApiError(xhr.status, detailOf(xhr.response) ?? `Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, "Could not reach the server."));
    xhr.send(form);
  });
}

export const api = {
  health: () => request<Health>("/health"),
  documents: () => request<DocumentInfo[]>("/documents"),
  uploadDocument,
  deleteDocument: (id: string) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  documentFileUrl: (id: string) => `${API_URL}/documents/${id}/file`,
  conversations: () => request<ConversationSummary[]>("/conversations"),
  conversation: (id: string) => request<Conversation>(`/conversations/${id}`),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${id}`, { method: "DELETE" }),
  feedback: (messageId: string, rating: Rating | null) =>
    postJson<void>("/feedback", { message_id: messageId, rating }),
  evalConfigs: () => request<EvalConfigInfo[]>("/eval/configs"),
  evalRuns: () => request<EvalRunSummary[]>("/eval/runs"),
  evalRun: (id: string) => request<EvalRunDetail>(`/eval/runs/${id}`),
  startEvalRun: (body: StartEvalRun) => postJson<EvalRunSummary>("/eval/runs", body),
};
