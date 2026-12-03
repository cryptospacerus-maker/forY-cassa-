"""Private PHP checkout bridge for Bellezza's verified test merchant."""

import json
from pathlib import Path
import re
import sys

from docs.hackathon.rehearsal.bellezza_b2_live import LivePayments, TEST_AMOUNT


def run(payments, request):
    operation = request["operation"]
    value = request.get("value", "")
    if operation == "preflight":
        payments.preflight()
        return {"ready": True}
    if operation == "create" and re.fullmatch(r"TEST-[0-9a-f]{16}", value):
        payments.preflight()
        return payments._call("create_payment", {
            "amount": TEST_AMOUNT, "description": f"Bellezza test {value}",
        })
    if operation == "read" and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value):
        return payments._call("get_payment", {"id": value})
    raise ValueError("Invalid checkout operation")


def main():
    try:
        token = Path(sys.argv[1]).read_text(encoding="utf-8").strip()
        request = json.loads(sys.stdin.buffer.read(2049))
        print(json.dumps(run(LivePayments(token, None), request)))
    except Exception:
        # Keep upstream bodies and credentials out of the web server logs.
        sys.exit(1)


if __name__ == "__main__":
    main()
