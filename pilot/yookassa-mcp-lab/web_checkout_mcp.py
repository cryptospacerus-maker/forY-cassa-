"""Private PHP checkout bridge for Bellezza's verified test merchant."""

import json
from pathlib import Path
import re
import sys

from docs.hackathon.rehearsal.bellezza_b2_live import LivePayments, TEST_AMOUNT


def run(payments, request, shop=None):
    operation = request["operation"]
    value = request.get("value", "")
    if operation == "preflight":
        if shop is None:
            payments.preflight()
        else:
            tools = payments.request("tools/list", {}).get("tools", [])
            names = {tool.get("name") for tool in tools if isinstance(tool, dict)}
            if not {"create_payment", "get_payment"} <= names:
                raise ValueError("Required payment tools are unavailable.")
        return {"ready": True}
    prefix = "TEST-" if shop is None else f"TEST-{shop}-"
    if operation == "create" and re.fullmatch(re.escape(prefix) + r"[0-9a-f]{16}", value):
        if shop is None:
            payments.preflight()
        result = payments._call("create_payment", {
            "amount": TEST_AMOUNT, "description": f"Bellezza test {value}",
        })
    elif operation == "read" and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value):
        result = payments._call("get_payment", {"id": value})
    else:
        raise ValueError("Invalid checkout operation")
    recipient = result.get("recipient") if shop is not None else None
    if isinstance(recipient, dict) and "account_id" in recipient and str(recipient["account_id"]) != shop:
        raise ValueError("Payment belongs to a different merchant.")
    return result


def main():
    try:
        token = Path(sys.argv[1]).read_text(encoding="utf-8").strip()
        request = json.loads(sys.stdin.buffer.read(2049))
        shop = sys.argv[2] if len(sys.argv) > 2 else None
        if shop is not None and not re.fullmatch(r"[0-9]{1,12}", shop):
            raise ValueError("Invalid test merchant.")
        print(json.dumps(run(LivePayments(token, None), request, shop)))
    except Exception:
        # Keep upstream bodies and credentials out of the web server logs.
        sys.exit(1)


if __name__ == "__main__":
    main()
