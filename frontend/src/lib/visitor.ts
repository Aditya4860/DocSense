const STORAGE_KEY = "docsense-visitor";
const VISITOR_HEADER = "X-Visitor-Id";
const VALID_ID = /^[A-Za-z0-9_-]{16,128}$/;

let cached: string | null = null;

function randomId(): string {
  // getRandomValues, unlike randomUUID, also works on plain-http addresses such as a LAN IP.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function storedId(): string {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored && VALID_ID.test(stored)) return stored;
    const created = randomId();
    localStorage.setItem(STORAGE_KEY, created);
    return created;
  } catch {
    return randomId(); // storage blocked: an id for this page load only
  }
}

/**
 * A random id this browser keeps. On the public demo the server keeps each id's uploads and
 * conversations private to it; a server not in demo mode ignores it.
 */
export function visitorId(): string | null {
  if (typeof window === "undefined") return null;
  cached ??= storedId();
  return cached;
}

/** `headers` plus this browser's visitor id. */
export function withVisitor(headers?: HeadersInit): Headers {
  const merged = new Headers(headers);
  const id = visitorId();
  if (id) merged.set(VISITOR_HEADER, id);
  return merged;
}

export function setVisitorHeader(xhr: XMLHttpRequest): void {
  const id = visitorId();
  if (id) xhr.setRequestHeader(VISITOR_HEADER, id);
}
