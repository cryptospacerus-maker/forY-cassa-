"""Export reviewed reconciliation examples for static hosting."""

from dataclasses import asdict, replace
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from business_agent.__main__ import FIXTURE_TOOL, ORDERS, fixture_request
from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import reconcile


def timed_out_request(method, params):
    raise TimeoutError


def main():
    lookup = McpPaymentLookup(fixture_request, FIXTURE_TOOL, "id")
    reports = {
        order_id: asdict(reconcile(order_id, ORDERS.get, lookup, trust_order_payment_id=True))
        for order_id in (*ORDERS, "unknown")
    }
    timeout_order = replace(ORDERS["ORD-1002"], id="ORD-1004", payment_id="demo-p04")
    reports[timeout_order.id] = asdict(reconcile(
        timeout_order.id, {timeout_order.id: timeout_order}.get,
        McpPaymentLookup(timed_out_request, FIXTURE_TOOL, "id"), trust_order_payment_id=True,
    ))
    script = "window.reconciliationDemo = " + json.dumps(reports, ensure_ascii=False, indent=2) + ";\n"
    (HERE / "site" / "reconciliation-data.js").write_text(script, encoding="utf-8")


if __name__ == "__main__":
    main()
