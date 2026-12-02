"""Private operator CLI for reconciliation against a YooKassa test store."""

import argparse
from dataclasses import asdict
import getpass
import json
from pathlib import Path
import sys
import warnings

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import Order, reconcile
from business_agent.yookassa_mcp import YooKassaPaymentRequest


def load_orders(path):
    if path.stat().st_mode & 0o077:
        raise ValueError("The order file must be private")
    records = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(records, dict) and records.get("schema") == "bellezza-test-checkout-v1":
        checkouts = records.get("checkouts")
        # PHP encodes an empty collection as [].
        if checkouts == []:
            checkouts = {}
        if not isinstance(checkouts, dict) or any(
            not isinstance(entry, dict) or not isinstance(entry.get("order"), dict)
            or entry["order"].get("id") != checkout_id
            for checkout_id, entry in checkouts.items()
        ):
            raise ValueError("Invalid checkout ledger")
        records = [entry["order"] for entry in checkouts.values()]
    if not isinstance(records, list):
        raise ValueError("Expected a list of orders")
    orders = {}
    for record in records:
        order = Order(**record)
        if (
            not isinstance(order.id, str) or not order.id.strip()
            or order.id in orders
            or order.status not in {"paid", "awaiting_payment"}
            or type(order.amount_minor) is not int or order.amount_minor <= 0
            or order.currency != "RUB"
            or (order.payment_id is not None and (
                not isinstance(order.payment_id, str)
                or not order.payment_id or order.payment_id != order.payment_id.strip()
            ))
        ):
            raise ValueError("Invalid test order")
        orders[order.id] = order
    return orders


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", type=Path, required=True, help="Private JSON order file")
    parser.add_argument("order_id")
    args = parser.parse_args()
    try:
        orders = load_orders(args.orders)
    except (OSError, ValueError, TypeError):
        parser.exit(2, "Не удалось прочитать файл заказов. Проверьте формат и права 0600.\n")

    def find_payment(payment_id):
        warnings.simplefilter("error", getpass.GetPassWarning)
        token = getpass.getpass("Токен MCP тестового магазина: ").strip()
        request = YooKassaPaymentRequest(token)
        return McpPaymentLookup(request, "get_payment", "id")(payment_id)

    try:
        result = reconcile(args.order_id, orders.get, find_payment, trust_order_payment_id=True)
    except (getpass.GetPassWarning, EOFError, ValueError):
        parser.exit(2, "Нужен токен MCP тестового магазина, введённый в терминале.\n")
    print(json.dumps({"source": "yookassa_mcp", **asdict(result)}, ensure_ascii=False))
    return 1 if result.outcome == "tool_error" else 0


if __name__ == "__main__":
    sys.exit(main())
