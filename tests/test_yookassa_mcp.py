import io
import json
import unittest
from email.message import Message
from urllib.error import URLError

from business_agent.mcp_payment import McpPaymentLookup
from business_agent.order_payment import Order, PaymentSourceError, reconcile
from business_agent.yookassa_mcp import PROTOCOL, URL, YooKassaPaymentRequest


class Response(io.BytesIO):
    def __init__(self, data, *, session=None):
        body = json.dumps(data).encode()
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        if session:
            self.headers["Mcp-Session-Id"] = session
            self.headers.replace_header("Content-Type", "text/event-stream")
            body = b": keepalive\n\nevent: message\ndata: " + body + b"\n\n"
        super().__init__(body)


class FakeMcp:
    def __init__(self, payment_id="test-payment"):
        self.calls = []
        self.payment_id = payment_id

    def open(self, request, timeout):
        data = json.loads(request.data)
        self.calls.append((request, data))
        method = data["method"]
        if method == "initialize":
            return Response({"id": 1, "result": {"protocolVersion": PROTOCOL}}, session="test-session")
        if method == "notifications/initialized":
            return Response(None)
        return Response({"id": 2, "result": {"structuredContent": {
            "id": self.payment_id,
            "status": "succeeded",
            "amount": {"value": "10.00", "currency": "RUB"},
        }}})


class YooKassaMcpTests(unittest.TestCase):
    def review(self, fake, order):
        transport = YooKassaPaymentRequest("dummy-token", opener=fake)
        lookup = McpPaymentLookup(transport, "get_payment", "id")
        return reconcile(order.id, {order.id: order}.get, lookup, trust_order_payment_id=True)

    def test_reads_only_the_server_linked_payment(self):
        order = Order("TEST-1", "awaiting_payment", 1000, "RUB", "test-payment")
        fake = FakeMcp()
        result = self.review(fake, order)
        self.assertEqual(result.outcome, "mismatch")
        self.assertEqual(result.payment.amount_minor, 1000)
        self.assertEqual([data["method"] for _, data in fake.calls], [
            "initialize", "notifications/initialized", "tools/call",
        ])
        self.assertNotIn("id", fake.calls[1][1])
        request, message = fake.calls[-1]
        self.assertEqual(message["params"], {"name": "get_payment", "arguments": {"id": "test-payment"}})
        self.assertEqual(request.full_url, URL)
        self.assertEqual(request.get_header("Authorization"), "Bearer dummy-token")
        self.assertEqual(request.get_header("Mcp-session-id"), "test-session")
        self.assertEqual(request.get_header("Mcp-protocol-version"), PROTOCOL)

    def test_missing_link_does_not_contact_mcp(self):
        fake = FakeMcp()
        result = self.review(fake, Order("TEST-1", "awaiting_payment", 1000, "RUB", None))
        self.assertEqual(result.outcome, "insufficient_data")
        self.assertEqual(fake.calls, [])

    def test_mcp_response_with_another_id_is_an_error(self):
        fake = FakeMcp(payment_id="other-payment")
        result = self.review(fake, Order("TEST-1", "awaiting_payment", 1000, "RUB", "test-payment"))
        self.assertEqual(result.outcome, "tool_error")
        self.assertIsNone(result.payment)

    def test_network_timeout_keeps_payment_status_unknown(self):
        class TimedOut:
            def open(self, request, timeout):
                raise URLError(TimeoutError())

        result = self.review(TimedOut(), Order("TEST-1", "paid", 1000, "RUB", "test-payment"))
        self.assertEqual(result.outcome, "tool_error")
        self.assertIn("не ответил вовремя", result.reason)
        self.assertIsNone(result.payment)

    def test_write_tool_is_rejected_before_connection(self):
        fake = FakeMcp()
        transport = YooKassaPaymentRequest("dummy-token", opener=fake)
        with self.assertRaises(PaymentSourceError):
            transport("tools/call", {"name": "create_payment", "arguments": {"id": "test-payment"}})
        self.assertEqual(fake.calls, [])
