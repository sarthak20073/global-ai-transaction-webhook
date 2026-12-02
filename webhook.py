"""Transaction webhook middleware service."""
import json
import os
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from event_store import EventStore
from webhook_helpers import (
    MAX_PAYLOAD_BYTES,
    build_slack_block_kit,
    forward_to_receiver,
    is_authorized,
    log_sanitized,
    parse_json_body,
    validate_transaction_payload,
)

BASE_DIR = Path(__file__).resolve().parent
EVENT_STORE = EventStore(BASE_DIR / "processed_events.sqlite3")
AUDIT_LOG = BASE_DIR / "webhook_audit.log"
IN_FLIGHT_EVENTS: set[str] = set()
IN_FLIGHT_LOCK = threading.Lock()


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass

    def reply(self, code: int, data: Dict[str, Any]) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        if self.path == "/health":
            self.reply(200, {"status": "ok"})
        else:
            self.reply(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/events/transaction":
            self.reply(404, {"error": "not_found"})
            return

        now_ts = utc_now_str()
        expected_token = os.environ.get("EVENT_TOKEN", "")
        webhook_url = os.environ.get("SLACK_WEBHOOK_URL", "")

        auth_header = self.headers.get("Authorization")
        if not is_authorized(auth_header, expected_token):
            log_sanitized(AUDIT_LOG, now_ts, "-", "rejected", "unauthorized")
            self.reply(401, {"error": "unauthorized"})
            return

        raw_len = self.headers.get("Content-Length")
        try:
            content_length = int(raw_len) if raw_len is not None else -1
        except ValueError:
            log_sanitized(AUDIT_LOG, now_ts, "-", "rejected", "invalid_content_length")
            self.reply(400, {"error": "invalid_content_length"})
            return

        if content_length <= 0 or content_length > MAX_PAYLOAD_BYTES:
            log_sanitized(AUDIT_LOG, now_ts, "-", "rejected", "invalid_payload_size")
            self.reply(400, {"error": "invalid_payload_size"})
            return

        raw_body = self.rfile.read(content_length)
        if len(raw_body) != content_length:
            log_sanitized(AUDIT_LOG, now_ts, "-", "rejected", "incomplete_body")
            self.reply(400, {"error": "incomplete_body"})
            return

        ok_json, parsed = parse_json_body(raw_body)
        if not ok_json:
            log_sanitized(AUDIT_LOG, now_ts, "-", "rejected", str(parsed))
            self.reply(400, {"error": str(parsed)})
            return

        ok_payload, reason = validate_transaction_payload(parsed)
        event_id = parsed.get("event_id") if isinstance(parsed.get("event_id"), str) else "-"
        if not ok_payload:
            log_sanitized(AUDIT_LOG, now_ts, event_id, "rejected", reason)
            self.reply(400, {"error": reason})
            return

        if parsed["event_type"] == "Transaction_Failed":
            log_sanitized(AUDIT_LOG, now_ts, event_id, "ignored_failed_event", "-")
            self.reply(202, {"status": "ignored", "event_id": event_id})
            return

        with IN_FLIGHT_LOCK:
            if event_id in IN_FLIGHT_EVENTS:
                log_sanitized(AUDIT_LOG, now_ts, event_id, "duplicate_in_flight", "-")
                self.reply(200, {"status": "accepted", "duplicate": True, "event_id": event_id})
                return
            if EVENT_STORE.is_processed(event_id):
                log_sanitized(AUDIT_LOG, now_ts, event_id, "duplicate_ignored", "-")
                self.reply(200, {"status": "accepted", "duplicate": True, "event_id": event_id})
                return
            IN_FLIGHT_EVENTS.add(event_id)

        try:
            if EVENT_STORE.is_processed(event_id):
                log_sanitized(AUDIT_LOG, now_ts, event_id, "duplicate_ignored", "-")
                self.reply(200, {"status": "accepted", "duplicate": True, "event_id": event_id})
                return

            slack_payload = build_slack_block_kit(parsed)
            status_code, resp_data = forward_to_receiver(webhook_url, slack_payload)

            if status_code == 200:
                EVENT_STORE.mark_processed(event_id, parsed["transaction_id"])
                log_sanitized(AUDIT_LOG, now_ts, event_id, "delivered", "-")
                self.reply(200, {"status": "delivered", "duplicate": False, "event_id": event_id})
            else:
                err_code = resp_data.get("error", "delivery_failed")
                log_sanitized(AUDIT_LOG, now_ts, event_id, "failed", err_code)
                self.reply(status_code, {"error": err_code, "event_id": event_id})
        finally:
            with IN_FLIGHT_LOCK:
                IN_FLIGHT_EVENTS.discard(event_id)


if __name__ == "__main__":
    if not os.environ.get("SLACK_WEBHOOK_URL") or not os.environ.get("EVENT_TOKEN"):
        raise SystemExit("Set environment variables first")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()