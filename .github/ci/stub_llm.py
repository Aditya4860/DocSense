"""Stand-in for an OpenAI-compatible LLM in CI: streams a fixed answer that cites source [1].

Standard library only, so it runs in a bare python image. It answers the two calls a first
question makes: GET /v1/models (the health check) and a streamed POST /v1/chat/completions.
"""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL = "stub-model"
ANSWER = "Passwords used on their own must be at least 15 characters long [1]."


def chunk(delta: dict[str, str] | None, usage: dict[str, int] | None = None) -> bytes:
    choices = [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": None}]
    body = {
        "id": "stub",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": MODEL,
        "choices": choices,
        "usage": usage,
    }
    return f"data: {json.dumps(body)}\n\n".encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if not self.path.rstrip("/").endswith("/models"):
            self.send_error(404)
            return
        self.send_json(
            {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "ci"}]}
        )

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        if not self.path.endswith("/chat/completions") or not request.get("stream"):
            self.send_error(400, "the stub only streams chat completions")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(chunk({"role": "assistant", "content": ""}))
        for word in ANSWER.split(" "):
            self.wfile.write(chunk({"content": word + " "}))
        self.wfile.write(
            chunk(None, {"prompt_tokens": 1500, "completion_tokens": 20, "total_tokens": 1520})
        )
        self.wfile.write(b"data: [DONE]\n\n")

    def send_json(self, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
