import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
FIXTURES = BASE / "fixtures"
WEBHOOK = "http://127.0.0.1:8765/events/transaction"
TOKEN = "local-test-secret-token"

fname = sys.argv[1]
raw = (FIXTURES / fname).read_bytes()
req = urllib.request.Request(
    WEBHOOK,
    data=raw,
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=3.0) as res:
        print(fname, "->", res.status, res.read().decode("utf-8", errors="replace"))
except urllib.error.HTTPError as err:
    print(fname, "->", err.code, err.read().decode("utf-8", errors="replace"))