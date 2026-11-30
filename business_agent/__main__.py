"""Run the order-and-payment scenario on synthetic data."""

import argparse
from dataclasses import asdict
import json

from .mcp_payment import McpPaymentLookup
from .order_payment import Order, Payment, reconcile


ORDERS = {
    "ORD-1001": Order("ORD-1001", "paid", 129_000, "RUB", "demo-p01"),
    "ORD-1002": Order("ORD-1002", "awaiting_payment", 75_000, "RUB", "demo-p02"),
    "ORD-1003": Order("ORD-1003", "awaiting_payment", 40_000, "RUB", None),
}
PAYMENTS = {
    "demo-p01": Payment("demo-p01", "ORD-1001", "succeeded", 129_000, "RUB"),
    "demo-p02": Payment("demo-p02", "ORD-1002", "succeeded", 75_000, "RUB"),
}
FIXTURE_TOOL = "fixture_payment_by_id"


def fixture_request(method, params):
    if method != "tools/call" or params["name"] != FIXTURE_TOOL:
        raise ValueError("Unexpected fixture request")
    payment = PAYMENTS.get(params["arguments"]["payment_id"])
    if payment is None:
        return {"isError": True, "content": [{"type": "text", "text": "Missing fixture payment"}]}
    whole, fractional = divmod(payment.amount_minor, 100)
    payload = {
        "id": payment.id,
        "status": payment.status,
        "amount": {"value": f"{whole}.{fractional:02d}", "currency": payment.currency},
        "metadata": {"order_id": payment.order_id},
    }
    return {"structuredContent": payload, "content": [{"type": "text", "text": json.dumps(payload)}]}


def main():
    parser = argparse.ArgumentParser(description="Сверка одного заказа и платежа на вымышленных данных.")
    parser.add_argument("order_id", metavar="НОМЕР_ЗАКАЗА")
    args = parser.parse_args()
    find_payment = McpPaymentLookup(fixture_request, FIXTURE_TOOL, "payment_id", "order_id")
    result = reconcile(args.order_id, ORDERS.get, find_payment)
    print(json.dumps({"source": "synthetic", "order_id": args.order_id, **asdict(result)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
