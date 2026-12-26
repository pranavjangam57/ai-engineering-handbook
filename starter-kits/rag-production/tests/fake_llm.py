"""
A stand-in for the Claude API, so the tests need no key and cost nothing.

It speaks real HTTP and the tests use the real Anthropic SDK, so an SDK or
dependency upgrade that breaks the client fails the tests.

The answer quotes the start of the first source. A word in the question picks another outcome:
REFUSE (safety refusal), LONG (cut off at max_tokens), BADKEY (HTTP 401).
"""

import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeClaude(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        context, question = body["messages"][0]["content"].rsplit("\n\nQuestion: ", 1)
        source = re.search(r'<source number="1" name="[^<>]+">\n(.+?)\n</source>', context, re.S).group(1)

        # The real API has the same two rules
        if not self.headers.get("authorization") or "BADKEY" in question:
            return self.reply(401, {"type": "error", "error": {
                "type": "authentication_error", "message": "invalid API key: internal-detail"}})
        if "fallbacks" in body and "server-side-fallback" not in self.headers.get("anthropic-beta", ""):
            return self.reply(400, {"type": "error", "error": {
                "type": "invalid_request_error", "message": "fallbacks: Extra inputs are not permitted"}})

        # Current models think first, so the answer is not the first block
        content = [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": f"{html.unescape(source)[:300]} [Source 1]"},
        ]
        stop_reason = "end_turn"
        if "REFUSE" in question:
            content, stop_reason = [], "refusal"
        elif "LONG" in question:
            stop_reason = "max_tokens"
        self.reply(200, {
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    def reply(self, status: int, data: dict):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def make_server(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), FakeClaude)
    server.requests = []
    return server


if __name__ == "__main__":
    make_server("0.0.0.0", 9000).serve_forever()
