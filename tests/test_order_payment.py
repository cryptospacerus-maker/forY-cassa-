import json
import subprocess
import sys
import unittest
from dataclasses import replace
from unittest.mock import Mock

from business_agent.__main__ import ORDERS, PAYMENTS
from business_agent.order_payment import reconcile


class OrderPaymentTest(unittest.TestCase):
    def test_demo_examples_through_command(self):
        for order_id, expected in {
            "ORD-1001": "matched",
            "ORD-1002": "mismatch",
            "ORD-1003": "insufficient_data",
        }.items():
            with self.subTest(order_id=order_id):
                result = subprocess.run(
                    [sys.executable, "-m", "business_agent", order_id],
                    check=True, capture_output=True, text=True, timeout=5,
                )
                report = json.loads(result.stdout)
                self.assertEqual(report["source"], "synthetic")
                self.assertEqual(report["order_id"], order_id)
                self.assertEqual(report["outcome"], expected)
                self.assertTrue(report["reason"] and report["next_step"])
                if expected == "mismatch":
                    self.assertEqual(report["order"]["status"], "awaiting_payment")
                    self.assertEqual(report["payment"]["status"], "succeeded")
                    self.assertIn("событие", report["next_step"])

    def test_unknown_order_or_missing_id_never_queries_payments(self):
        find_payment = Mock()
        for order_id in ("ORD-9999", "ORD-1003"):
            result = reconcile(order_id, ORDERS.get, find_payment)
            self.assertEqual(result.outcome, "insufficient_data")
            self.assertIsNone(result.payment)
        find_payment.assert_not_called()

    def test_payment_lookup_is_bound_to_the_order(self):
        expected = ORDERS["ORD-1002"]
        for payment in (None, replace(PAYMENTS["demo-p02"], order_id="ORD-OTHER")):
            with self.subTest(payment=payment):
                find_payment = Mock(return_value=payment)
                result = reconcile(expected.id, ORDERS.get, find_payment)
                find_payment.assert_called_once_with(expected.payment_id)
                self.assertEqual(result.outcome, "insufficient_data")
                self.assertIsNone(result.payment)

    def test_amount_or_currency_mismatch(self):
        for fields in ({"amount_minor": 80_000}, {"currency": "USD"}):
            with self.subTest(fields=fields):
                payment = replace(PAYMENTS["demo-p02"], **fields)
                result = reconcile("ORD-1002", ORDERS.get, lambda _: payment)
                self.assertEqual(result.outcome, "mismatch")
                self.assertIn("Сумма или валюта", result.reason)

    def test_timeout_keeps_payment_status_unknown(self):
        timed_out = Mock(side_effect=TimeoutError)
        find_payment = Mock()
        no_order = reconcile("ORD-1001", timed_out, find_payment)
        self.assertEqual(no_order.outcome, "tool_error")
        self.assertIsNone(no_order.order)
        find_payment.assert_not_called()

        no_payment = reconcile("ORD-1001", ORDERS.get, timed_out)
        self.assertEqual(no_payment.outcome, "tool_error")
        self.assertEqual(no_payment.order, ORDERS["ORD-1001"])
        self.assertIsNone(no_payment.payment)
