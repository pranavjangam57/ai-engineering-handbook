"""
A stand-in for OpenAI's Chat Completions API, for the recorder in migration-lab/.

It rejects what the documentation says that the models reject. Whether the real ones do is for
the recorder to find out.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SAMPLING = {"temperature", "top_p", "logprobs", "top_logprobs"}


def loose(schema) -> bool:
    """Strict schemas need every property to be required, and no other properties."""
    if isinstance(schema, list):
        return any(map(loose, schema))
    if not isinstance(schema, dict):
        return False
    if schema.get("type") == "object" and (schema.get("additionalProperties") is not False or schema["required"] != list(schema["properties"])):
        return True
    return any(map(loose, schema.values()))


def request_error(body: dict) -> str | None:
    if body["model"].startswith("gpt-6"):
        effort = body.get("reasoning_effort", "medium")
        if "max_tokens" in body:
            return "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead."
        if "stop" in body:
            return "Unsupported parameter: 'stop' is not supported with this model."
        if effort != "none" and (used := SAMPLING & set(body)):
            return f"Unsupported parameter: {sorted(used)} is not supported with this model."
        if effort != "none" and "tools" in body:
            return "Function tools with reasoning_effort are not supported for this model in /v1/chat/completions."
    elif "reasoning_effort" in body:
        return "Unrecognized request argument supplied: reasoning_effort"

    output = body.get("response_format", {})
    if output.get("type") == "json_object" and "json" not in json.dumps(body["messages"]).lower():
        return "'messages' must contain the word 'json' in some form, to use 'response_format' of type 'json_object'."
    if output.get("type") == "json_schema" and loose(output["json_schema"]["schema"]):
        return "Invalid schema for response_format"

    # Every function call needs its result right after it
    calls = set()
    for message in body["messages"]:
        if message["role"] == "tool":
            calls.remove(message["tool_call_id"])
        elif calls:
            return "An assistant message with 'tool_calls' must be followed by tool messages"
        calls |= {call["id"] for call in message.get("tool_calls", [])}
    return None


def completion(model: str, message: dict, tokens: tuple[int, int] = (100, 10)) -> dict:
    """message: {"content": text}, {"refusal": text} or {"tool_calls": [{"name": ..., "arguments": {...}}]}"""
    calls = [
        {"id": f"call_{i}", "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
        for i, c in enumerate(message.get("tool_calls", []))
    ]
    return {
        "id": "chatcmpl-test", "object": "chat.completion", "created": 1, "model": model, "system_fingerprint": "fp_test",
        "choices": [{
            "index": 0,
            "finish_reason": message.get("finish_reason", "tool_calls" if calls else "stop"),
            "message": {"role": "assistant", "content": message.get("content"), "refusal": message.get("refusal"), **({"tool_calls": calls} if calls else {})},
        }],
        "usage": {"prompt_tokens": tokens[0], "completion_tokens": tokens[1], "total_tokens": sum(tokens)},
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        if message := request_error(body):
            return self.send(400, {"error": {"message": message, "type": "invalid_request_error", "param": None, "code": "unsupported_parameter"}})
        answer = self.server.answer(body)
        if isinstance(answer, str):  # Something that isn't from the API, such as the login page of a Wi-Fi network
            return self.send(200, answer)
        if isinstance(answer, tuple):  # An HTTP status and an error code, for example (404, "model_not_found")
            status, code = answer
            return self.send(status, {"error": {"message": f"This is {code}", "type": code, "param": None, "code": code}})
        self.send(200, completion(body["model"], answer))

    def send(self, status: int, data: dict | str):
        payload = (data if isinstance(data, str) else json.dumps(data)).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("retry-after-ms", "1")  # The SDK waits this long before it tries again
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def make_server() -> ThreadingHTTPServer:
    """server.answer: a function from request to message, (status, code) or text. server.requests: what arrived."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.answer = [], lambda body: {"content": "ok"}
    return server
