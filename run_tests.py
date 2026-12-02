import json
import urllib.error
import urllib.request
from pathlib import Path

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


def send_fixture(name: str, with_auth: bool = True):
    raw = (FIXTURES / name).read_bytes()
    hdrs = {"Authorization": f"Bearer {TOKEN}"} if with_auth else {}
    code, text = call("POST", f"{WEBHOOK}/events/transaction", raw, hdrs)
    print(f"{name} (auth={with_auth}) -> {code}: {text}")


def set_mode(mode: str):
    code, text = call("POST", f"{RECEIVER}/mode", json.dumps({"mode": mode}).encode("utf-8"))
    print(f"Mode -> {mode} ({code}): {text}")


def main():
    print("Health:", call("GET", f"{WEBHOOK}/health"), call("GET", f"{RECEIVER}/health"))

    for f in [
        "01_event.json",
        "02_event.json",
        "03_event.json",
        "04_event.json",
        "05_event.json",
        "06_malformed.txt",
        "07_event.json",
    ]:
        send_fixture(f)

    for mode, fname in [("rate_limit", "08_event.json"), ("failure", "09_event.json"), ("timeout", "10_event.json")]:
        set_mode(mode)
        send_fixture(fname)
        set_mode("normal")
        send_fixture(fname)

    send_fixture("01_event.json", with_auth=False)
    print("Receipts:", call("GET", f"{RECEIVER}/receipts"))


if __name__ == "__main__":
    main()