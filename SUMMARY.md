# Technical Summary — Transaction Webhook Middleware

## Architecture Overview
- **Webhook Middleware (`webhook.py`, port `8765`):** Receives incoming transaction events via `POST /events/transaction` and exposes `GET /health`. Coordinates authentication, validation, deduplication state, Slack Block Kit formatting, and forwarding to the target webhook URL.
- **Helpers & Formatting (`webhook_helpers.py`):** Handles Bearer token verification (`EVENT_TOKEN`), JSON parsing and required-field/amount validation, non-success status filtering (`202`), and Slack Block Kit message construction (`Transaction successful`, `Transaction ID`, `Timestamp`, `Amount`, `Currency`, `Status`, and context footer).
- **Persistent Event Store (`event_store.py`):** Tracks processed and in-flight events across restarts so duplicate `event_id` deliveries return `200` with `"duplicate": true` without sending duplicate Slack notifications.
- **Local Receiver (`receiver.py`, port `8766`):** Accepts forwarded payloads on `/notify`, stores delivery receipts (`delivery_receipts.jsonl`), exposes `GET /receipts`, and supports `GET /health`.

## Key Status & Error Handling
- `200`: Valid `success` event delivered (or duplicate event idempotently accepted with `"duplicate": true`).
- `202`: Valid event with non-success status ignored without forwarding.
- `400`: Malformed JSON, missing required fields, or invalid amount.
- `401`: Missing or invalid `Authorization` Bearer token.
- `502` / `503` / `504`: Mapped upstream server error, rate-limit, or timeout conditions during fault simulation.

## Verification Highlights
- Verified `/health` on both `8765` and `8766`.
- Tested fixtures `01` through `10`, unauthorized request (`401`), duplicate handling (`"duplicate": true`), and 5 valid Slack Block Kit delivery receipts via `GET /receipts`.