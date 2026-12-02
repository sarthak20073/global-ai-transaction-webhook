import hmac
import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from pathlib import Path
from typing import Any, Dict, Tuple

MAX_PAYLOAD_BYTES = 16384
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ALLOWED_CURRENCIES = {"INR", "USD"}
ALLOWED_STATUSES = {"success", "failed"}
ALLOWED_EVENT_TYPES = {"Transaction_Success", "Transaction_Failed"}


def log_sanitized(
    log_path: Path,
    utc_ts: str,
    event_id: str,
    status_label: str,
    error_code: str = "-",
) -> None:
    line = (
        f"{utc_ts} | event_id={event_id} | status={status_label} "
        f"| error={error_code}\n"
    )
    with log_path.open("a", encoding="utf-8") as f:
        f.write(line)


def is_authorized(auth_header: str | None, expected_token: str) -> bool:
    if not auth_header or not expected_token:
        return False
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0] != "Bearer":
        return False
    provided = parts[1].strip()
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected_token.encode("utf-8"))


def parse_json_body(raw_bytes: bytes) -> Tuple[bool, Any]:
    if not raw_bytes:
        return False, "empty_body"
    try:
        text = raw_bytes.decode("utf-8")
        data = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, "invalid_json"
    if not isinstance(data, dict):
        return False, "payload_not_object"
    return True, data


def is_valid_utc_z(ts: Any) -> bool:
    if not isinstance(ts, str) or not ts.endswith("Z"):
        return False
    iso_candidate = ts[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError:
        return False
    return dt.tzinfo is not None and dt.utcoffset().total_seconds() == 0


def validate_transaction_payload(payload: Dict[str, Any]) -> Tuple[bool, str]:
    required = {
        "event_id",
        "event_type",
        "transaction_id",
        "timestamp",
        "amount",
        "currency",
        "status",
    }
    if not required.issubset(payload.keys()):
        return False, "missing_required_fields"

    event_id = payload["event_id"]
    transaction_id = payload["transaction_id"]
    event_type = payload["event_type"]
    timestamp = payload["timestamp"]
    amount = payload["amount"]
    currency = payload["currency"]
    status = payload["status"]

    if not isinstance(event_id, str) or not ID_PATTERN.match(event_id):
        return False, "invalid_event_id"
    if not isinstance(transaction_id, str) or not ID_PATTERN.match(transaction_id):
        return False, "invalid_transaction_id"
    if not isinstance(event_type, str) or event_type not in ALLOWED_EVENT_TYPES:
        return False, "invalid_event_type"
    if not is_valid_utc_z(timestamp):
        return False, "invalid_timestamp"

    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return False, "invalid_amount"

    if not isinstance(currency, str) or currency not in ALLOWED_CURRENCIES:
        return False, "invalid_currency"
    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        return False, "invalid_status"

    if event_type == "Transaction_Success" and status != "success":
        return False, "inconsistent_event_status"
    if event_type == "Transaction_Failed" and status != "failed":
        return False, "inconsistent_event_status"

    return True, "ok"


def format_major_amount(minor_units: int) -> str:
    major = (Decimal(minor_units) / Decimal(100)).quantize(Decimal("0.01"))
    return f"{major:.2f}"


def build_slack_block_kit(payload: Dict[str, Any]) -> Dict[str, Any]:
    tx_id = payload["transaction_id"]
    ts = payload["timestamp"]
    formatted_amount = format_major_amount(payload["amount"])
    currency = payload["currency"]

    fields = [
        {"type": "plain_text", "text": f"Transaction ID: {tx_id}"},
        {"type": "plain_text", "text": f"Timestamp: {ts}"},
        {"type": "plain_text", "text": f"Amount: {formatted_amount}"},
        {"type": "plain_text", "text": f"Currency: {currency}"},
        {"type": "plain_text", "text": "Status: success"},
    ]

    return {
        "text": "Transaction successful",
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": "Transaction successful"},
            },
            {
                "type": "section",
                "fields": fields,
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "plain_text",
                        "text": "Global AI Services India | Transaction monitor",
                    }
                ],
            },
        ],
    }


def forward_to_receiver(webhook_url: str, slack_payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    body_bytes = json.dumps(slack_payload).encode("utf-8")
    req = urllib.request.Request(
        url=webhook_url,
        data=body_bytes,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=1.0) as resp:
            status_code = resp.getcode() or HTTPStatus.OK
            if 200 <= status_code < 300:
                return 200, {"status": "delivered"}
            return 502, {"error": "receiver_bad_gateway"}
    except urllib.error.HTTPError as exc:
        code = exc.code
        if code == 429:
            return 503, {"error": "upstream_rate_limited"}
        if 500 <= code <= 599:
            return 502, {"error": "upstream_server_error"}
        return 502, {"error": "upstream_http_error"}
    except TimeoutError:
        return 504, {"error": "upstream_timeout"}
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError):
            return 504, {"error": "upstream_timeout"}
        return 502, {"error": "upstream_connection_failed"}
    except (OSError, InvalidOperation):
        return 502, {"error": "forwarding_error"}