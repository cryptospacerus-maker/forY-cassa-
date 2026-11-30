"""Run the order-and-payment scenario on synthetic data."""

import argparse
from dataclasses import asdict
import json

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


def main():
    parser = argparse.ArgumentParser(description="Сверка одного заказа и платежа на вымышленных данных.")
    parser.add_argument("order_id", metavar="НОМЕР_ЗАКАЗА")
    args = parser.parse_args()
    result = reconcile(args.order_id, ORDERS.get, PAYMENTS.get)
    print(json.dumps({"source": "synthetic", "order_id": args.order_id, **asdict(result)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
