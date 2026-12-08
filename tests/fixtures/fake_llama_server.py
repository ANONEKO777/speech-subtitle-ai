import argparse
import http.server
import json
import os
import sys

parser = argparse.ArgumentParser()
parser.add_argument("-m")
parser.add_argument("--host", required=True)
parser.add_argument("--port", type=int, required=True)
parser.add_argument("-ngl")
parser.add_argument("-c")
parser.add_argument("-np")
parser.add_argument("--cache-ram")
parser.add_argument("--no-webui", action="store_true")
parser.add_argument("--cors-origins")
parser.add_argument("--no-cors-credentials", action="store_true")
parser.add_argument("--die", action="store_true")
args = parser.parse_args()
if args.die:
    sys.exit(3)
KEY = os.environ.get("LLAMA_API_KEY", "")
if dump := os.environ.get("VST_FAKE_LLAMA_DUMP"):
    with open(dump, "w", encoding="utf-8") as out:
        json.dump({"argv": sys.argv[1:], "key": KEY}, out)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()
        self.wfile.write(b"ok")

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        admitted = not KEY or self.headers.get("Authorization") == f"Bearer {KEY}"
        self.send_response(200 if admitted else 401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        said = {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok": 1}'}}]}
        self.wfile.write(json.dumps(said if admitted else {"error": "Invalid API Key"}).encode())

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return None


http.server.HTTPServer((args.host, args.port), Handler).serve_forever()
