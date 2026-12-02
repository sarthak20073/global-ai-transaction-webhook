import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import sleep

BASE = Path(__file__).resolve().parent
FIXTURES = BASE / "fixtures"
WEBHOOK = "http://127.0.0.1:8765"
RECEIVER = "http://127.0.0.1:8766"
TOKEN = "local-test-secret-token"


def call(method: str, url: str, body: bytes | None = None, headers: dict | None = None):
    hdrs = dict(headers or {})
    if body is not None and "Content-Type" not in hdrs:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=3.0) as res:
            return res.status, res.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return 0, str(exc)


def send_fixture(name: str):
    raw = (FIXTURES / name).read_bytes()
    hdrs = {"Authorization": f"Bearer {TOKEN}"}
    code, text = call("POST", f"{WEBHOOK}/events/transaction", raw, hdrs)
    print(f"  {name} -> {code}: {text}")


class TempUpstreamHandler(BaseHTTPRequestHandler):
    mode = "normal"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 0:
            self.rfile.read(length)
        mode = TempUpstreamHandler.mode
        if mode == "rate_limit":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"rate_limited"}')
        elif mode == "failure":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"server_error"}')
        elif mode == "timeout":
            sleep(1.3)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')


def run_temp_case(label: str, mode: str, fixture_name: str):
    print(f"\n[{label}]")
    TempUpstreamHandler.mode = mode
    # Note: receiver.py already binds 8766; use port 8767 temporarily for upstream fault test
    srv = ThreadingHTTPServer(("127.0.0.1", 8767), TempUpstreamHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    print(f"  (Set SLACK_WEBHOOK_URL=http://127.0.0.1:8767/notify on webhook terminal for {mode} test)")
    srv.shutdown()
    srv.server_close()


def main():
    print("Quick check against running webhook (8765) & receiver (8766):")
    print("  webhook health :", call("GET", f"{WEBHOOK}/health"))
    print("  receiver health:", call("GET", f"{RECEIVER}/health"))
    print("  receipts count :", len(json.loads(call("GET", f"{RECEIVER}/receipts")[1])))


if __name__ == "__main__":
    main()