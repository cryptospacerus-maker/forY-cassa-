import json
import unittest
from unittest.mock import Mock

from business_agent.__main__ import ORDERS, fixture_request
from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import reconcile


def payment(**changes):
    return {
        "id": "demo-p02",
        "status": "succeeded",
        "amount": {"value": "750.00", "currency": "RUB"},
        "metadata": {"merchant_order": "ORD-1002", "internal_reference": "unused"},
        **changes,
    }


def demo(request):
    lookup = McpPaymentLookup(request, "fixture_read", "id", "merchant_order")
    return reconcile("ORD-1002", ORDERS.get, lookup)


class McpPaymentTest(unittest.TestCase):
    def test_documented_get_payment_uses_the_link_from_the_order(self):
        request = Mock(wraps=fixture_request)
        lookup = McpPaymentLookup(request, "get_payment", "id")
        review = reconcile("ORD-1002", ORDERS.get, lookup, trust_order_payment_id=True)
        request.assert_called_once_with("tools/call", {
            "name": "get_payment", "arguments": {"id": "demo-p02"},
        })
        self.assertEqual(review.outcome, "mismatch")
        self.assertEqual(review.payment.id, "demo-p02")
        self.assertEqual(review.payment.amount_minor, 75_000)
        self.assertIsNone(review.payment.order_id)
        self.assertIn("событие", review.next_step)

    def test_documented_payment_without_confirmed_link_does_not_prove_a_match(self):
        payload = payment(description="ORD-1002", metadata={"order_id": "ORD-1002"})
        request = Mock(return_value={"structuredContent": payload})
        lookup = McpPaymentLookup(request, "get_payment", "id")
        review = reconcile("ORD-1002", ORDERS.get, lookup)
        self.assertEqual(review.outcome, "insufficient_data")
        self.assertIsNone(review.payment)

        request.reset_mock()
        review = reconcile("ORD-1003", ORDERS.get, lookup, trust_order_payment_id=True)
        self.assertEqual(review.outcome, "insufficient_data")
        self.assertIsNone(review.payment)
        request.assert_not_called()

    def test_documented_get_payment_rejects_another_payment_id(self):
        payload = payment(id="demo-foreign")
        del payload["metadata"]
        request = Mock(return_value={"structuredContent": payload})
        lookup = McpPaymentLookup(request, "get_payment", "id")
        review = reconcile("ORD-1002", ORDERS.get, lookup, trust_order_payment_id=True)
        self.assertEqual(review.outcome, "tool_error")
        self.assertIsNone(review.payment)

    def test_only_calls_the_bound_read_tool_with_the_linked_id(self):
        request = Mock(return_value={"structuredContent": payment()})
        review = demo(request)
        request.assert_called_once_with("tools/call", {
            "name": "fixture_read", "arguments": {"id": "demo-p02"},
        })
        self.assertEqual(review.outcome, "mismatch")
        self.assertEqual(review.payment.amount_minor, 75_000)
        self.assertEqual(review.payment.order_id, "ORD-1002")

    def test_treats_the_text_json_as_a_fallback(self):
        request = Mock(return_value={"content": [{"type": "text", "text": json.dumps(
            payment(amount={"value": "750.01", "currency": "RUB"}),
        )}]})
        review = demo(request)
        self.assertEqual(review.outcome, "mismatch")
        self.assertEqual(review.payment.amount_minor, 75_001)

    def test_requires_the_order_link_from_the_configured_metadata_key(self):
        for metadata in (None, {}, {"order_id": "ORD-1002"}, {"merchant_order": "ORD-OTHER"}):
            with self.subTest(metadata=metadata):
                request = Mock(return_value={"structuredContent": payment(metadata=metadata)})
                review = demo(request)
                self.assertEqual(review.outcome, "insufficient_data")
                self.assertIsNone(review.payment)

    def test_timeout_and_transport_failure_preserve_the_unknown_payment(self):
        for error in (TimeoutError, ConnectionError):
            with self.subTest(error=error):
                request = Mock(side_effect=error)
                review = demo(request)
                self.assertEqual(review.outcome, "tool_error")
                self.assertEqual(review.order.id, "ORD-1002")
                self.assertIsNone(review.payment)
                self.assertEqual(request.call_count, 1)

    def test_unsupported_payment_status_is_a_tool_error_at_either_amount(self):
        for value in ("750.00", "749.99"):
            with self.subTest(value=value):
                request = Mock(return_value={"structuredContent": payment(
                    status="bogus", amount={"value": value, "currency": "RUB"},
                )})
                review = demo(request)
                self.assertEqual(review.outcome, "tool_error")
                self.assertIsNone(review.payment)

    def test_rejects_bad_tool_results_without_reporting_an_unrelated_payment(self):
        for result in (
            {"isError": True, "structuredContent": payment()},
            {"structuredContent": payment(id="demo-foreign")},
            {"structuredContent": payment(amount={"value": "750.001", "currency": "RUB"})},
            {"structuredContent": payment(amount={"value": "NaN", "currency": "RUB"})},
            {"content": [{"type": "text", "text": "ошибка"}]},
        ):
            with self.subTest(result=result):
                review = demo(Mock(return_value=result))
                self.assertEqual(review.outcome, "tool_error")
                self.assertIsNone(review.payment)
