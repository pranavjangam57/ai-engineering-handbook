"""
A stand-in for the Claude API. The guides' code runs against it with the real SDK over real HTTP.

It rejects requests that the documented API rejects, so a guide can't pass with a call that
would fail for readers. It can't tell you what a real model would answer.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MODELS = json.loads((Path(__file__).parent.parent / "docs/core-llm/models.json").read_text())["models"]

# Structured outputs and strict tools don't support these
UNSUPPORTED_KEYWORDS = {"minimum", "maximum", "multipleOf", "minLength", "maxLength", "nullable"}


def schema_error(schema) -> str | None:
    if isinstance(schema, list):
        return next(filter(None, map(schema_error, schema)), None)
    if not isinstance(schema, dict):
        return None
    if schema.get("type") == "object" and schema.get("additionalProperties") is not False:
        return "additionalProperties must be false"
    # Names under "properties" are the user's, not keywords
    if used := UNSUPPORTED_KEYWORDS & set(schema):
        return f"unsupported keyword: {used}"
    children = [v for k, v in schema.items() if k not in ("properties", "$defs")]
    children += [s for k in ("properties", "$defs") for s in schema.get(k, {}).values()]
    return schema_error(children)


def request_error(body: dict, betas: str) -> str | None:
    model, messages = body["model"], body["messages"]
    always_thinks = not model.startswith("claude-haiku")
    if "max_tokens" not in body:
        return "max_tokens: Field required"
    for name in ("temperature", "top_p", "top_k"):
        if name in body:
            return f"{name} is not supported"
    if body.get("thinking", {}).get("type") == "enabled":
        return "thinking: budget_tokens is not supported for this model"
    if always_thinks and body.get("thinking", {}).get("type") == "disabled":
        return "thinking: disabled is not supported for this model"
    if always_thinks and body.get("tool_choice", {}).get("type") in ("any", "tool"):
        return 'tool_choice: type "tool" and "any" are not supported for this model'
    if "fallbacks" in body and "server-side-fallback-2026-07-01" not in betas:
        return "fallbacks: Extra inputs are not permitted"
    if messages[-1]["role"] == "assistant":
        return "This model does not support assistant message prefill"

    for tool in body.get("tools", []):
        if tool["input_schema"].get("type") != "object":
            return "tools.input_schema.type: Field required"
        if tool.get("strict") and (error := schema_error(tool["input_schema"])):
            return error
    if output := body.get("output_config", {}).get("format"):
        if error := schema_error(output["schema"]):
            return error

    # Every tool call needs its result in the very next message, and every result its call
    calls = set()
    for message in messages:
        blocks = [] if isinstance(message["content"], str) else message["content"]
        if calls != {b["tool_use_id"] for b in blocks if b["type"] == "tool_result"}:
            return "tool_use ids and tool_result blocks don't match"
        calls = {b["id"] for b in blocks if b["type"] == "tool_use"}
        if any(b["type"] == "thinking" and b["signature"] != "signed" for b in blocks):
            return "Invalid signature in thinking block"
    return None


def reply(text: str = "", tools: list[tuple[str, dict]] = (), stop_reason: str | None = None) -> dict:
    """One model reply. Like the real ones, it starts with a thinking block that has no text."""
    content = [{"type": "thinking", "thinking": "", "signature": "signed"}]
    if text:
        content.append({"type": "text", "text": text})
    content += [{"type": "tool_use", "id": f"toolu_{i}", "name": n, "input": a} for i, (n, a) in enumerate(tools)]
    return {"content": content, "stop_reason": stop_reason or ("tool_use" if tools else "end_turn")}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"] not in MODELS:
            return self.send(404, error=("not_found_error", f"model: {body['model']}"))
        if message := request_error(body, self.headers.get("anthropic-beta", "")):
            return self.send(400, error=("invalid_request_error", message))
        self.server.requests.append(body)
        answer = self.server.answer
        result = answer(body) if callable(answer) else answer.pop(0)
        if isinstance(result, int):  # An HTTP status, for example 529
            return self.send(result, error=("api_error", "try later"))
        self.send(200, {
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}, **result,
        })

    def send(self, status: int, data: dict | None = None, error: tuple[str, str] | None = None):
        if error:
            data = {"type": "error", "error": {"type": error[0], "message": error[1]}}
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def make_server() -> ThreadingHTTPServer:
    """server.answer: a list of replies, or a function from request to reply. server.requests: what arrived."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.answer = [], []
    return server
