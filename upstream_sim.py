import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import sleep

MODE = sys.argv[1] if len(sys.argv) > 1 else "normal"


class H(BaseHTTPRequestHandler):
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
        ln = int(self.headers.get("Content-Length", "0"))
        if ln > 0:
            self.rfile.read(ln)
        if MODE == "rate_limit":
            self.send_response(429)
            self.end_headers()
            self.wfile.write(b'{"error":"rate_limit"}')
        elif MODE == "failure":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"down"}')
        elif MODE == "timeout":
            sleep(1.3)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8766), H).serve_forever()